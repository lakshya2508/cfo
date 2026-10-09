"""Provider boundary used by market-data API routes."""

from collections.abc import Callable
from datetime import datetime
from typing import Protocol

from app.config import Settings
from app.schemas import Instrument, MarketStatusResponse, OHLCVResponse, PriceResponse


class MarketDataProvider(Protocol):
    """Contract implemented by mock and future authorized data providers."""

    def resolve_symbol(self, query: str) -> Instrument | None:
        """Resolve a supported symbol or alias to an exchange-qualified instrument."""

    async def get_price(self, instrument: Instrument) -> PriceResponse:
        """Return a price observation with source and freshness metadata."""

    async def get_ohlcv(self, instrument: Instrument, limit: int) -> OHLCVResponse:
        """Return historical open/high/low/close/volume observations."""

    async def get_market_status(self, exchange: str, observed_at: datetime) -> MarketStatusResponse:
        """Return the exchange status observation."""


ProviderFactory = Callable[[Settings], MarketDataProvider]
_PROVIDER_FACTORIES: dict[str, ProviderFactory] = {}


def register_provider(name: str, factory: ProviderFactory) -> None:
    """Register a concrete adapter factory under a stable configuration name."""
    normalized = name.strip().lower()
    if not normalized or normalized == "mock":
        raise ValueError("provider name must be non-empty and cannot replace the mock provider")
    if normalized in _PROVIDER_FACTORIES:
        raise ValueError(f"market-data provider {normalized!r} is already registered")
    _PROVIDER_FACTORIES[normalized] = factory


def create_provider(settings: Settings) -> MarketDataProvider:
    """Construct the selected adapter and fail closed for unregistered providers."""
    name = settings.market_data_provider.strip().lower()
    if name == "mock":
        if settings.app_env == "production":
            raise ValueError("the mock market-data provider cannot be used in production")
        from app.market_data.mock_provider import MockMarketDataProvider

        return MockMarketDataProvider()
    factory = _PROVIDER_FACTORIES.get(name)
    if factory is None:
        raise ValueError(f"market-data provider {name!r} is not registered")
    provider = factory(settings)
    if not all(callable(getattr(provider, method, None)) for method in (
        "resolve_symbol", "get_price", "get_ohlcv", "get_market_status"
    )):
        raise TypeError(f"market-data provider {name!r} does not satisfy the provider contract")
    return provider
