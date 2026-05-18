from __future__ import annotations

from collections import Counter

from app.llm.policy import REPORT_DISCLAIMER
from app.schemas.analysis import AnalyzeResponse, Citation, ScenarioOutlook, SourceComparison
from app.schemas.article import ArticleCandidate, ArticleInsight

POSITIVE_TERMS = {
    "benefit",
    "benefiting",
    "stronger",
    "improves",
    "improved",
    "growth",
    "upside",
    "demand",
    "discipline",
    "milestone",
    "renewed",
    "win",
    "launch",
    "partnership",
    "expansion",
    "raises",
}

NEGATIVE_TERMS = {
    "risk",
    "risks",
    "pressure",
    "regulatory",
    "scrutiny",
    "uncertainty",
    "delay",
    "delays",
    "competition",
    "bearish",
    "macro",
    "crash",
    "lawsuit",
    "cuts",
    "decline",
}

RISK_TERMS = {
    "risk",
    "risks",
    "pressure",
    "regulatory",
    "scrutiny",
    "uncertainty",
    "delay",
    "competition",
    "lawsuit",
    "crash",
    "pricing",
    "margin",
}


def _text(article: ArticleCandidate) -> str:
    return " ".join(
        value
        for value in [article.title, article.description, article.snippet, article.full_text]
        if value
    )


def _sentence(text: str, fallback: str) -> str:
    candidates = [part.strip() for part in text.replace("\n", " ").split(".") if part.strip()]
    if not candidates:
        return fallback
    return candidates[0][:260]


def _sentiment(text: str) -> str:
    lowered = text.lower()
    positive = sum(1 for term in POSITIVE_TERMS if term in lowered)
    negative = sum(1 for term in NEGATIVE_TERMS if term in lowered)
    if positive and negative:
        return "mixed"
    if positive > negative:
        return "positive"
    if negative > positive:
        return "negative"
    return "neutral"


def extract_article_insight(topic: str, article: ArticleCandidate) -> ArticleInsight:
    text = _text(article)
    sentiment = _sentiment(text)
    summary = _sentence(text, f"{article.title} discusses {topic}.")
    source = article.source_domain or article.source_name or "a source"

    bull_points: list[str] = []
    bear_points: list[str] = []
    risks: list[str] = []

    lowered = text.lower()
    if sentiment in {"positive", "mixed"}:
        bull_points.append(f"{source} frames upside around: {summary}")
    if sentiment in {"negative", "mixed"}:
        bear_points.append(f"{source} raises caution around: {summary}")

    if any(term in lowered for term in RISK_TERMS):
        risks.append(f"Risk signal from {source}: {summary}")

    if not bull_points and sentiment == "neutral":
        bull_points.append(f"Neutral coverage from {source} adds context: {summary}")
    if not bear_points and sentiment == "neutral":
        bear_points.append(f"No clear negative claim in {source}; monitor whether this item becomes material: {summary}")
    if not risks:
        risks.append(f"Limited risk detail in {source}; article may require full-text review: {article.title}")

    return ArticleInsight(
        title=article.title,
        url=article.url,
        source_domain=article.source_domain,
        summary=summary,
        sentiment=sentiment,  # type: ignore[arg-type]
        bull_points=bull_points[:2],
        bear_points=bear_points[:2],
        risks=risks[:2],
        key_entities=[topic],
    )


def synthesize_report(topic: str, insights: list[ArticleInsight]) -> AnalyzeResponse:
    sentiment_counts = Counter(insight.sentiment for insight in insights)
    if sentiment_counts.get("mixed") or (
        sentiment_counts.get("positive", 0) and sentiment_counts.get("negative", 0)
    ):
        sentiment = "mixed"
    else:
        sentiment = sentiment_counts.most_common(1)[0][0] if insights else "neutral"

    bull = _unique(point for insight in insights for point in insight.bull_points)[:5]
    bear = _unique(point for insight in insights for point in insight.bear_points)[:5]
    risks = _unique(point for insight in insights for point in insight.risks)[:5]
    domains = _unique(insight.source_domain for insight in insights if insight.source_domain)
    summaries = _unique(insight.summary for insight in insights)[:3]

    tldr = _build_tldr(topic, sentiment, summaries, len(insights))

    return AnalyzeResponse(
        topic=topic,
        tldr=tldr,
        sentiment=sentiment,  # type: ignore[arg-type]
        bullCase=bull or [f"No clear upside narrative was found in the available {topic} coverage."],
        bearCase=bear or [f"No clear downside narrative was found in the available {topic} coverage."],
        risks=risks or [f"Coverage volume for {topic} is limited; conclusions may change with more sources."],
        scenarioOutlook=ScenarioOutlook(
            upside=[
                _scenario_sentence(topic, "Upside", bull, "coverage confirms stronger customer demand, execution wins, or strategic momentum")
            ],
            base=[
                _scenario_sentence(topic, "Base", summaries, "new coverage remains sparse or mostly descriptive")
            ],
            downside=[
                _scenario_sentence(topic, "Downside", risks or bear, "risks in the current articles become more prominent")
            ],
        ),
        sourceComparison=SourceComparison(
            consensus=[
                _comparison_sentence(topic, summaries, "Consensus")
            ],
            divergences=[
                _comparison_sentence(topic, bull + bear, "Divergence")
            ],
            source_domains=domains,
        ),
        citations=[
            Citation(title=insight.title, url=str(insight.url), source_domain=insight.source_domain)
            for insight in insights
        ],
        disclaimer=REPORT_DISCLAIMER,
    )


def _build_tldr(topic: str, sentiment: str, summaries: list[str], count: int) -> str:
    if not summaries:
        return f"No usable recent article evidence was found for {topic}."
    lead = summaries[0]
    support = f" Additional coverage includes {summaries[1]}" if len(summaries) > 1 else ""
    return (
        f"Recent coverage of {topic} is {sentiment} across {count} article(s). "
        f"The main signal is: {lead}.{support}"
    )


def _scenario_sentence(topic: str, label: str, evidence: list[str], fallback: str) -> str:
    if evidence:
        return f"{label} scenario for {topic}: {evidence[0]}"
    return f"{label} scenario for {topic}: {fallback}."


def _comparison_sentence(topic: str, evidence: list[str], label: str) -> str:
    if evidence:
        return f"{label} for {topic}: {evidence[0]}"
    return f"{label} for {topic}: available sources do not yet show a strong shared narrative."


def _unique(values) -> list:
    seen = set()
    output = []
    for value in values:
        if not value or value in seen:
            continue
        seen.add(value)
        output.append(value)
    return output
