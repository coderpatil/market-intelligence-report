from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, HttpUrl

ProviderName = Literal["tavily", "gnews", "manual"]


class ArticleCandidate(BaseModel):
    provider: ProviderName
    external_id: str | None = None
    title: str
    description: str | None = None
    snippet: str | None = None
    full_text: str | None = None
    url: HttpUrl
    canonical_url: HttpUrl | None = None
    source_name: str | None = None
    source_domain: str | None = None
    author: str | None = None
    language: str | None = None
    country: str | None = None
    published_at: datetime | None = None
    image_url: HttpUrl | None = None
    provider_payload: dict[str, Any] = Field(default_factory=dict)
    retrieval_score: float | None = None
    fetch_strategy: Literal["snippet_only", "selective_full_text", "full_text"] = "snippet_only"


class ArticleInsight(BaseModel):
    title: str
    url: HttpUrl
    source_domain: str | None = None
    summary: str
    sentiment: Literal["positive", "neutral", "negative", "mixed"]
    bull_points: list[str] = Field(default_factory=list)
    bear_points: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    key_entities: list[str] = Field(default_factory=list)

