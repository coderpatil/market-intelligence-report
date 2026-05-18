from typing import Literal

from pydantic import BaseModel, Field


class AnalyzeRequest(BaseModel):
    topic: str = Field(min_length=2, max_length=120)
    recipientEmail: str | None = Field(
        default=None,
        pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
        description="Optional email address that should receive the generated report.",
    )


class ScenarioOutlook(BaseModel):
    upside: list[str] = Field(default_factory=list)
    base: list[str] = Field(default_factory=list)
    downside: list[str] = Field(default_factory=list)


class SourceComparison(BaseModel):
    consensus: list[str] = Field(default_factory=list)
    divergences: list[str] = Field(default_factory=list)
    source_domains: list[str] = Field(default_factory=list)


class Citation(BaseModel):
    title: str
    url: str
    source_domain: str | None = None


class AnalyzeResponse(BaseModel):
    topic: str
    tldr: str
    sentiment: Literal["positive", "neutral", "negative", "mixed"]
    bullCase: list[str]
    bearCase: list[str]
    risks: list[str]
    scenarioOutlook: ScenarioOutlook
    sourceComparison: SourceComparison
    citations: list[Citation]
    emailSent: bool = False
    emailRecipient: str | None = None
    emailError: str | None = None
    disclaimer: str = (
        "For informational market analysis only. Not financial advice and not a "
        "recommendation to buy or sell securities."
    )
