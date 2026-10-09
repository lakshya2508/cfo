"""NSE authorized stock-wise CM CSV feed over SFTP.

This adapter consumes only the licensed Stock-wise Product. It does not scrape
NSE's public website and does not synthesize missing quotes or history.
"""

import asyncio
import csv
import logging
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from app.config import Settings
from app.market_data.provider import register_provider
from app.schemas import (
    Instrument,
    MarketDataProvenance,
    MarketStatusResponse,
    OHLCVCandle,
    OHLCVResponse,
    PriceResponse,
)

logger = logging.getLogger(__name__)
_IST = ZoneInfo("Asia/Kolkata")
_EPOCH = datetime(1980, 1, 1, tzinfo=_IST)
_HOSTS = ("eodsftp1.nseindia.com", "eodsftp2.nseindia.com")
_CN_FIELDS = 21


class MarketDataUnavailable(RuntimeError):
    """Raised when a requested value is absent, stale, or unsupported."""


def parse_stockwise_csv(content: str) -> dict[str, dict[str, Any]]:
    """Parse NSE CN/PN rows using the Stock-wise Product field order.

    Prices are preserved as their textual decimal units; callers must confirm
    scale and timestamp behavior against their subscribed sample files.
    """
    result: dict[str, dict[str, Any]] = {}
    for row in csv.reader(content.splitlines()):
        if not row or (row[0].strip().upper() == "CODE"):
            continue
        if row[0].strip().upper() not in {"CN", "PN"}:
            continue
        if len(row) != _CN_FIELDS:
            raise ValueError("unexpected NSE stock-wise record width")
        symbol = row[1].strip().upper()
        if not symbol:
            continue
        try:
            seconds = Decimal(row[4].strip())
            observed_at = _EPOCH + timedelta(seconds=float(seconds))
            values = {
                "timestamp": observed_at.astimezone(UTC),
                "bid": Decimal(row[5].strip() or "0"),
                "ask": Decimal(row[7].strip() or "0"),
                "price": Decimal(row[9].strip()),
                "volume": int(Decimal(row[10].strip() or "0")),
                "open": Decimal(row[12].strip()),
                "high": Decimal(row[13].strip()),
                "low": Decimal(row[14].strip()),
                "previous_close": Decimal(row[15].strip()),
            }
        except (InvalidOperation, ValueError, OverflowError) as error:
            raise ValueError("invalid NSE stock-wise numeric field") from error
        if values["price"] <= 0 or values["volume"] < 0:
            continue
        result[symbol] = values
    return result


class NseStockwiseProvider:
    """Poll the subscribed NSE CSV feed and expose its latest current-day data."""

    source = "NSE Data & Analytics - Stock-wise CM Feed"

    def __init__(self, settings: Settings) -> None:
        self.username = settings.nse_stockwise_username.strip()
        self.private_key = settings.nse_stockwise_private_key_path
        self.known_hosts = settings.nse_stockwise_known_hosts_path
        self.poll_seconds = settings.nse_stockwise_poll_seconds
        self.max_age_seconds = settings.nse_stockwise_max_age_seconds
        self.remote_root = settings.nse_stockwise_remote_root.strip("/")
        self.symbols = {
            item.strip().upper()
            for item in settings.nse_stockwise_symbols.split(",")
            if item.strip()
        }
        if not self.username or not self.private_key or not self.known_hosts or not self.symbols:
            raise ValueError(
                "NSE stock-wise requires username, symbols, private-key path, "
                "and known-hosts path"
            )
        if not self.private_key.is_file() or not self.known_hosts.is_file():
            raise ValueError("NSE stock-wise key and known-hosts files must exist on the API host")
        self._quotes: dict[str, dict[str, Any]] = {}
        self._lock = asyncio.Lock()
        self._task: asyncio.Task[None] | None = None
        self._closed = False

    def resolve_symbol(self, query: str) -> Instrument | None:
        normalized = query.strip().upper()
        if ":" in normalized:
            exchange, normalized = normalized.split(":", maxsplit=1)
            if exchange != "NSE":
                return None
        if normalized not in self.symbols:
            return None
        return Instrument(symbol=normalized, exchange="NSE", name=normalized, data_mode="live")

    async def start(self) -> None:
        if self._task is None:
            self._task = asyncio.create_task(self._poll_forever(), name="nse-stockwise-feed")

    async def close(self) -> None:
        self._closed = True
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def get_price(self, instrument: Instrument) -> PriceResponse:
        quote = await self._get_fresh(instrument.symbol)
        change = quote["price"] - quote["previous_close"]
        change_percent = (
            change / quote["previous_close"] * Decimal("100")
            if quote["previous_close"] else Decimal("0")
        )
        return PriceResponse(
            instrument=instrument,
            price=quote["price"],
            previous_close=quote["previous_close"],
            change=change,
            change_percent=change_percent.quantize(Decimal("0.01")),
            volume=quote["volume"],
            provenance=self._provenance(quote["timestamp"]),
        )

    async def get_ohlcv(self, instrument: Instrument, limit: int) -> OHLCVResponse:
        quote = await self._get_fresh(instrument.symbol)
        candle = OHLCVCandle(
            timestamp=quote["timestamp"],
            open=quote["open"],
            high=quote["high"],
            low=quote["low"],
            close=quote["price"],
            volume=quote["volume"],
        )
        return OHLCVResponse(
            instrument=instrument,
            interval="1d",
            candles=[candle],
            provenance=self._provenance(quote["timestamp"]),
        )

    async def get_market_status(self, exchange: str, observed_at: datetime) -> MarketStatusResponse:
        raise MarketDataUnavailable(
            "NSE stock-wise quote feed does not provide authoritative market status"
        )

    async def _get_fresh(self, symbol: str) -> dict[str, Any]:
        async with self._lock:
            quote = self._quotes.get(symbol)
        if quote is None:
            raise MarketDataUnavailable("No NSE stock-wise quote is available yet")
        age = (datetime.now(UTC) - quote["timestamp"]).total_seconds()
        if age < -30 or age > self.max_age_seconds:
            raise MarketDataUnavailable("NSE stock-wise quote is stale or has an invalid timestamp")
        return quote

    async def _poll_forever(self) -> None:
        while not self._closed:
            try:
                updates = await self._fetch_latest_file()
                async with self._lock:
                    self._quotes.update(
                        {key: value for key, value in updates.items() if key in self.symbols}
                    )
            except asyncio.CancelledError:
                raise
            except Exception as error:
                # Do not log exception strings: transport errors can include connection details.
                logger.warning(
                    "nse_stockwise_poll_failed", extra={"error_type": type(error).__name__}
                )
            await asyncio.sleep(self.poll_seconds)

    async def _fetch_latest_file(self) -> dict[str, dict[str, Any]]:
        try:
            import asyncssh
        except ImportError as error:
            raise RuntimeError("asyncssh dependency is not installed") from error

        day = datetime.now(_IST).date()
        remote_day = day.strftime("%d%m%Y")
        directory = "/".join(part for part in (self.remote_root, "OUT", remote_day) if part)
        filename_pattern = re.compile(rf"^{re.escape(self.username)}_{remote_day}_(\d{{6}})\.csv$")
        for host in _HOSTS:
            try:
                async with asyncssh.connect(
                    host,
                    port=7010,
                    username=self.username,
                    client_keys=[str(self.private_key)],
                    known_hosts=str(self.known_hosts),
                    connect_timeout=10,
                ) as connection:
                    async with connection.start_sftp_client() as sftp:
                        names = await sftp.listdir(directory)
                        candidates = sorted(
                            (name for name in names if filename_pattern.fullmatch(Path(name).name)),
                            key=lambda name: filename_pattern.fullmatch(Path(name).name).group(1),
                        )
                        if not candidates:
                            raise FileNotFoundError("no current NSE stock-wise file")
                        remote_path = f"{directory}/{Path(candidates[-1]).name}"
                        async with sftp.open(remote_path, "r", encoding="utf-8") as feed_file:
                            content = await feed_file.read()
                        return parse_stockwise_csv(content)
            except asyncio.CancelledError:
                raise
            except Exception:
                continue
        raise ConnectionError("both NSE stock-wise endpoints are unavailable")

    @classmethod
    def _provenance(cls, observed_at: datetime) -> MarketDataProvenance:
        return MarketDataProvenance(
            source=cls.source,
            observed_at=observed_at,
            freshness="live",
            data_mode="live",
        )


register_provider("nse_stockwise", NseStockwiseProvider)
