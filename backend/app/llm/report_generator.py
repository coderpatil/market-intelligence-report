from __future__ import annotations

import json

from openai import AsyncOpenAI

from app.core.config import Settings
from app.llm.policy import REPORT_DISCLAIMER
from app.schemas.analysis import AnalyzeResponse
from app.schemas.article import ArticleCandidate
from app.services.analysis_service import extract_article_insight, synthesize_report


class LLMReportError(RuntimeError):
    pass


async def generate_llm_report(
    topic: str,
    articles: list[ArticleCandidate],
    settings: Settings,
) -> AnalyzeResponse:
    if not settings.openai_api_key:
        return _fallback_report(topic, articles)

    client = AsyncOpenAI(api_key=settings.openai_api_key, timeout=settings.request_timeout_seconds)
    article_payload = [
        {
            "title": article.title,
            "description": article.description,
            "snippet": article.snippet,
            "full_text": article.full_text,
            "url": str(article.url),
            "source_domain": article.source_domain,
            "published_at": article.published_at.isoformat() if article.published_at else None,
        }
        for article in articles
    ]

    try:
        response = await client.responses.parse(
            model=settings.openai_model,
            text_format=AnalyzeResponse,
            instructions=(
                "You are a market intelligence analyst. Create structured analysis from "
                "news articles. Do not provide financial advice, buy/sell calls, price "
                "targets, expected returns, or certainty about future stock movement. "
                "Always include balanced bull and bear cases, concrete risks, scenario "
                "outlooks, source comparison, citations, and this exact disclaimer: "
                f"{REPORT_DISCLAIMER} "
                "Avoid generic reusable phrases such as 'stronger execution and durable demand' "
                "unless those words are directly supported by the supplied articles. Every bullet "
                "must reference a concrete article fact, headline claim, company action, source "
                "narrative, or stated risk from the supplied article payload. If coverage is sparse "
                "or off-topic, say that plainly instead of filling with boilerplate."
            ),
            input=(
                f"Topic: {topic}\n\n"
                "Analyze these normalized article candidates and return only schema-valid "
                "structured output. Use source URLs only from the supplied articles. "
                "Prioritize specificity over optimism. Do not invent facts. If an article is not "
                "really about the topic, mention that in risks/source comparison.\n\n"
                f"{json.dumps(article_payload, ensure_ascii=False)}"
            ),
            temperature=0.2,
        )
    except Exception as exc:  # OpenAI errors should degrade without breaking the endpoint.
        raise LLMReportError(str(exc)) from exc

    parsed = response.output_parsed
    parsed.emailSent = False
    parsed.emailRecipient = None
    if not parsed.disclaimer:
        parsed.disclaimer = REPORT_DISCLAIMER
    return parsed


def _fallback_report(topic: str, articles: list[ArticleCandidate]) -> AnalyzeResponse:
    insights = [extract_article_insight(topic, article) for article in articles]
    return synthesize_report(topic, insights)

