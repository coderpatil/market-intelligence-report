from __future__ import annotations

import logging
import smtplib
from typing import TypedDict

import anyio
from langgraph.graph import END, StateGraph

from app.core.config import Settings
from app.llm.policy import REPORT_DISCLAIMER
from app.llm.report_generator import LLMReportError, generate_llm_report
from app.schemas.analysis import AnalyzeResponse, Citation
from app.schemas.article import ArticleCandidate, ArticleInsight
from app.services.analysis_service import extract_article_insight, synthesize_report
from app.services.email_service import EmailDeliveryError, send_report_email
from app.services.news_providers import fetch_news
from app.utils.dedup import deduplicate_articles

logger = logging.getLogger(__name__)


class MarketGraphState(TypedDict, total=False):
    topic: str
    recipient_email: str | None
    settings: Settings
    articles: list[ArticleCandidate]
    deduped_articles: list[ArticleCandidate]
    insights: list[ArticleInsight]
    draft_report: AnalyzeResponse
    report: AnalyzeResponse
    email_sent: bool
    email_error: str | None


async def fetch_node(state: MarketGraphState) -> MarketGraphState:
    settings = state["settings"]
    articles = await fetch_news(state["topic"], settings)
    return {"articles": articles[: settings.max_articles]}


def dedup_node(state: MarketGraphState) -> MarketGraphState:
    return {"deduped_articles": deduplicate_articles(state.get("articles", []))}


def researcher_node(state: MarketGraphState) -> MarketGraphState:
    """Researcher: read normalized articles and extract article-level evidence."""
    topic = state["topic"]
    insights = [
        extract_article_insight(topic, article) for article in state.get("deduped_articles", [])
    ]
    return {"insights": insights}


async def analyst_node(state: MarketGraphState) -> MarketGraphState:
    """Analyst: synthesize evidence into the structured market report."""
    try:
        report = await generate_llm_report(
            state["topic"],
            state.get("deduped_articles", []),
            state["settings"],
        )
    except LLMReportError:
        report = synthesize_report(state["topic"], state.get("insights", []))
    return {"draft_report": report}


def editor_node(state: MarketGraphState) -> MarketGraphState:
    """Editor: enforce product guardrails and response completeness."""
    report = state.get("draft_report")
    if report is None:
        report = synthesize_report(state["topic"], state.get("insights", []))

    report.disclaimer = REPORT_DISCLAIMER
    report.emailSent = False
    report.emailRecipient = state.get("recipient_email")
    report.emailError = None

    if not report.risks:
        report.risks = ["Evidence is incomplete; review source articles before acting on the analysis."]

    if not report.bullCase:
        report.bullCase = ["Upside case requires stronger evidence across multiple sources."]

    if not report.bearCase:
        report.bearCase = ["Bear case requires monitoring execution, macro, and competitive risks."]

    if not report.citations:
        report.citations = [
            Citation(title=article.title, url=article.url, source_domain=article.source_domain)
            for article in state.get("deduped_articles", [])
        ]

    return {"report": report}


async def email_sender_node(state: MarketGraphState) -> MarketGraphState:
    """Email sender: send the edited report to the API-provided recipient."""
    report = state["report"]
    recipient = state.get("recipient_email")
    if not recipient:
        logger.info("No recipientEmail provided; skipping email delivery")
        return {"report": report, "email_sent": False, "email_error": None}

    logger.info("Sending report email", extra={"recipient": recipient, "topic": report.topic})
    try:
        await anyio.to_thread.run_sync(send_report_email, report, recipient, state["settings"])
        report.emailSent = True
        report.emailRecipient = recipient
        report.emailError = None
        logger.info("Report email accepted by SMTP", extra={"recipient": recipient, "topic": report.topic})
        return {"report": report, "email_sent": True, "email_error": None}
    except (EmailDeliveryError, OSError, smtplib.SMTPException) as exc:
        report.emailSent = False
        report.emailRecipient = recipient
        report.emailError = str(exc)
        logger.warning(
            "Report email failed",
            extra={"recipient": recipient, "topic": report.topic, "error": str(exc)},
        )
        return {"report": report, "email_sent": False, "email_error": str(exc)}


def build_market_graph():
    graph = StateGraph(MarketGraphState)
    graph.add_node("fetch_news", fetch_node)
    graph.add_node("deduplicate", dedup_node)
    graph.add_node("researcher", researcher_node)
    graph.add_node("analyst", analyst_node)
    graph.add_node("editor", editor_node)
    graph.add_node("email_sender", email_sender_node)

    graph.set_entry_point("fetch_news")
    graph.add_edge("fetch_news", "deduplicate")
    graph.add_edge("deduplicate", "researcher")
    graph.add_edge("researcher", "analyst")
    graph.add_edge("analyst", "editor")
    graph.add_edge("editor", "email_sender")
    graph.add_edge("email_sender", END)
    return graph.compile()


async def run_market_analysis(
    topic: str,
    settings: Settings,
    recipient_email: str | None = None,
) -> AnalyzeResponse:
    graph = build_market_graph()
    result = await graph.ainvoke(
        {"topic": topic, "settings": settings, "recipient_email": recipient_email}
    )
    return result["report"]


async def run_market_analysis_state(
    topic: str,
    settings: Settings,
    recipient_email: str | None = None,
) -> MarketGraphState:
    graph = build_market_graph()
    return await graph.ainvoke(
        {"topic": topic, "settings": settings, "recipient_email": recipient_email}
    )
