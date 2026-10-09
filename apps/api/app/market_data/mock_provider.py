"""Deterministic synthetic market data for local development only."""

import hashlib
import random
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.schemas import (
    Instrument,
    MarketDataProvenance,
    MarketStatusResponse,
    OHLCVCandle,
    OHLCVResponse,
    PriceResponse,
)

_INSTRUMENTS = {
    "TCS": ("Tata Consultancy Services", Decimal("3500.00"), ("Tata Consultancy Services",)),
    "INFY": ("Infosys", Decimal("1500.00"), ("Infosys Limited",)),
    "RELIANCE": ("Reliance Industries", Decimal("2900.00"), ("Reliance Industries Limited",)),
    "HDFCBANK": ("HDFC Bank", Decimal("1700.00"), ("HDFC Bank Limited",)),
    "SBIN": ("State Bank of India", Decimal("800.00"), ("State Bank of India",)),
}
_MARKET_TZ = ZoneInfo("Asia/Kolkata")


class MockMarketDataProvider:
    """Provide reproducible, explicitly simulated examples for development and tests."""

    source = "mock-synthetic"

    def __init__(self) -> None:
        self._aliases: dict[str, str] = {}
        for symbol, (name, _, aliases) in _INSTRUMENTS.items():
            self._aliases[symbol.casefold()] = symbol
            self._aliases[name.casefold()] = symbol
            for alias in aliases:
                self._aliases[alias.casefold()] = symbol

    def resolve_symbol(self, query: str) -> Instrument | None:
        normalized = query.strip().upper()
        exchange = "NSE"
        if ":" in normalized:
            exchange, normalized = normalized.split(":", maxsplit=1)
        if exchange not in {"NSE", "BSE"}:
            return None

        symbol = self._aliases.get(normalized.casefold())
        if symbol is None:
            return None
        name = _INSTRUMENTS[symbol][0]
        return Instrument(symbol=symbol, exchange=exchange, name=name)

    async def get_price(self, instrument: Instrument) -> PriceResponse:
        observed_at = datetime.now(UTC)
        base = _INSTRUMENTS[instrument.symbol][1]
        seed = self._seed(instrument.symbol)
        change = Decimal(seed % 101 - 50) / Decimal("10")
        previous_close = base - change
        price = base
        change_percent = (change / previous_close * Decimal("100")).quantize(Decimal("0.01"))
        return PriceResponse(
            instrument=instrument,
            price=price,
            previous_close=previous_close,
            change=change,
            change_percent=change_percent,
            volume=500_000 + seed * 17,
            provenance=self._provenance(observed_at),
        )

    async def get_ohlcv(self, instrument: Instrument, limit: int) -> OHLCVResponse:
        observed_at = datetime.now(UTC)
        seed = self._seed(instrument.symbol)
        rng = random.Random(seed)
        base = _INSTRUMENTS[instrument.symbol][1]
        candles: list[OHLCVCandle] = []
        cursor = base
        for offset in reversed(range(limit)):
            movement = Decimal(str(round(rng.uniform(-0.018, 0.018), 4)))
            open_price = cursor
            close = max(Decimal("1"), open_price * (Decimal("1") + movement))
            high_padding = Decimal(str(round(rng.uniform(0, 0.008), 4)))
            low_padding = Decimal(str(round(rng.uniform(0, 0.008), 4)))
            high = max(open_price, close) * (Decimal("1") + high_padding)
            low = min(open_price, close) * (Decimal("1") - low_padding)
            candle_time = observed_at - timedelta(days=offset)
            candles.append(
                OHLCVCandle(
                    timestamp=candle_time,
                    open=open_price.quantize(Decimal("0.01")),
                    high=high.quantize(Decimal("0.01")),
                    low=low.quantize(Decimal("0.01")),
                    close=close.quantize(Decimal("0.01")),
                    volume=rng.randint(250_000, 1_500_000),
                )
            )
            cursor = close
        return OHLCVResponse(
            instrument=instrument,
            interval="1d",
            candles=candles,
            provenance=self._provenance(observed_at),
        )

    async def get_market_status(self, exchange: str, observed_at: datetime) -> MarketStatusResponse:
        local_time = observed_at.astimezone(_MARKET_TZ)
        is_weekday = local_time.weekday() < 5
        session_time = local_time.time().replace(tzinfo=None)
        within_session = time(9, 15) <= session_time <= time(15, 30)
        status = "open" if is_weekday and within_session else "closed"
        return MarketStatusResponse(
            exchange=exchange,
            status=status,
            session_note="Simulated weekday session window; exchange holidays are not modeled.",
            provenance=self._provenance(observed_at),
        )

    @classmethod
    def _provenance(cls, observed_at: datetime) -> MarketDataProvenance:
        return MarketDataProvenance(source=cls.source, observed_at=observed_at)

    @staticmethod
    def _seed(symbol: str) -> int:
        return int.from_bytes(hashlib.sha256(symbol.encode("utf-8")).digest()[:4], "big")
