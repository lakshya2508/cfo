"""Provider boundary for current, authorized research and index context."""

from typing import Protocol

from app.research.schemas import FilingRecord, NewsRecord, SectorPerformanceRecord


class ResearchProvider(Protocol):
    """Implementations must use authorized feeds and preserve source timestamps/URLs."""

    name: str

    async def get_news(self, symbol: str, limit: int) -> list[NewsRecord]:
        """Return source-attributed news, excluding social posts and unverified rumors."""

    async def get_filings(self, symbol: str, limit: int) -> list[FilingRecord]:
        """Return exchange/issuer filings with official document URLs and publish times."""

    async def get_sector_performance(self, symbol: str) -> list[SectorPerformanceRecord]:
        """Return authorized sector-index observations with their as-of times."""
