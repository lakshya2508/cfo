"""Normalized, provenance-preserving research provider contracts."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator


class ResearchRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=500)
    summary: str | None = Field(default=None, max_length=5000)
    published_at: datetime
    retrieved_at: datetime
    source_name: str = Field(min_length=1, max_length=200)
    source_type: Literal["official_filing", "reputable_news"]
    source_url: HttpUrl
    symbol: str = Field(min_length=1, max_length=30)

    @field_validator("published_at", "retrieved_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("research timestamps must include a timezone")
        return value


class NewsRecord(ResearchRecord):
    source_type: Literal["reputable_news"] = "reputable_news"


class FilingRecord(ResearchRecord):
    source_type: Literal["official_filing"] = "official_filing"
    filing_category: str = Field(min_length=1, max_length=120)


class SectorPerformanceRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    provider: str = Field(min_length=1, max_length=120)
    sector: str = Field(min_length=1, max_length=120)
    index_symbol: str = Field(min_length=1, max_length=40)
    change_percent: float
    as_of: datetime
    retrieved_at: datetime
    source_name: str = Field(min_length=1, max_length=200)
    source_type: Literal["official_exchange", "authorized_provider"]
    source_url: HttpUrl

    @field_validator("as_of", "retrieved_at")
    @classmethod
    def require_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("sector timestamps must include a timezone")
        return value


class ResearchResponse(BaseModel):
    provider: str | None
    status: Literal["available", "unavailable"]
    limitation: str | None = None
    news: list[NewsRecord] = Field(default_factory=list)
    filings: list[FilingRecord] = Field(default_factory=list)
    sectors: list[SectorPerformanceRecord] = Field(default_factory=list)
