from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlparse

import httpx

from app.core.config import Settings
from app.schemas.article import ArticleCandidate


class NewsProviderError(RuntimeError):
    pass


def _domain(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.")


def _parse_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


class TavilyProvider:
    def __init__(self, api_key: str, timeout: float) -> None:
        self.api_key = api_key
        self.timeout = timeout

    async def search(self, topic: str, max_results: int) -> list[ArticleCandidate]:
        payload: dict[str, Any] = {
            "api_key": self.api_key,
            "query": f"{topic} market news",
            "topic": "news",
            "search_depth": "basic",
            "max_results": max_results,
            "days": 7,
            "include_answer": False,
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.post("https://api.tavily.com/search", json=payload)
        if response.status_code >= 400:
            raise NewsProviderError(f"Tavily failed with {response.status_code}")

        data = response.json()
        articles: list[ArticleCandidate] = []
        for item in data.get("results", []):
            url = item.get("url")
            title = item.get("title")
            if not url or not title:
                continue
            articles.append(
                ArticleCandidate(
                    provider="tavily",
                    title=title,
                    description=item.get("content"),
                    snippet=item.get("content"),
                    full_text=item.get("raw_content"),
                    url=url,
                    source_domain=_domain(url),
                    provider_payload=item,
                    retrieval_score=item.get("score"),
                    fetch_strategy="full_text" if item.get("raw_content") else "snippet_only",
                )
            )
        return articles


class GNewsProvider:
    def __init__(self, api_key: str, timeout: float) -> None:
        self.api_key = api_key
        self.timeout = timeout

    async def search(self, topic: str, max_results: int) -> list[ArticleCandidate]:
        params = {
            "q": topic,
            "apikey": self.api_key,
            "lang": "en",
            "max": max_results,
            "sortby": "publishedAt",
        }
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            response = await client.get("https://gnews.io/api/v4/search", params=params)
        if response.status_code >= 400:
            raise NewsProviderError(f"GNews failed with {response.status_code}")

        data = response.json()
        articles: list[ArticleCandidate] = []
        for item in data.get("articles", []):
            url = item.get("url")
            title = item.get("title")
            if not url or not title:
                continue
            source = item.get("source") or {}
            articles.append(
                ArticleCandidate(
                    provider="gnews",
                    external_id=item.get("id"),
                    title=title,
                    description=item.get("description"),
                    snippet=item.get("content") or item.get("description"),
                    full_text=None,
                    url=url,
                    source_name=source.get("name"),
                    source_domain=_domain(source.get("url") or url),
                    published_at=_parse_datetime(item.get("publishedAt")),
                    image_url=item.get("image"),
                    provider_payload=item,
                    fetch_strategy="snippet_only",
                )
            )
        return articles


def sample_articles(topic: str) -> list[ArticleCandidate]:
    now = datetime.now(UTC)
    return [
        ArticleCandidate(
            provider="manual",
            title=f"{topic} demand narrative improves after product update",
            description=(
                f"Coverage frames {topic} as benefiting from stronger demand signals, "
                "cost discipline, and renewed investor attention."
            ),
            snippet=(
                "Analysts and industry coverage focused on demand indicators, margin "
                "discipline, and execution milestones while noting that competitive "
                "pressure remains elevated."
            ),
            url="https://example.com/market-positive",
            source_name="Example Markets",
            source_domain="example.com",
            published_at=now - timedelta(hours=3),
        ),
        ArticleCandidate(
            provider="manual",
            title=f"{topic} faces margin and regulatory questions",
            description=(
                f"Recent reporting highlights risks for {topic}, including margin pressure, "
                "policy uncertainty, and execution delays."
            ),
            snippet=(
                "The bearish framing centers on price competition, regulatory scrutiny, "
                "and uncertainty about whether recent operational improvements can persist."
            ),
            url="https://sample-news.test/market-risks",
            source_name="Sample News",
            source_domain="sample-news.test",
            published_at=now - timedelta(hours=5),
        ),
        ArticleCandidate(
            provider="manual",
            title=f"Mixed source reaction to {topic} strategic outlook",
            description=(
                "Sources broadly agree the next phase depends on execution, but diverge on "
                "how durable current demand and cost improvements are."
            ),
            snippet=(
                "Some coverage emphasizes upside from new initiatives, while other outlets "
                "stress macro sensitivity, execution risk, and credibility of management targets."
            ),
            url="https://analysis.local/source-comparison",
            source_name="Analysis Local",
            source_domain="analysis.local",
            published_at=now - timedelta(hours=8),
        ),
    ]


def _is_relevant(article: ArticleCandidate, topic: str) -> bool:
    topic_tokens = {token.lower() for token in topic.replace("-", " ").split() if len(token) > 2}
    if not topic_tokens:
        return True
    text = " ".join(
        value or ""
        for value in [article.title, article.description, article.snippet, article.full_text]
    ).lower()
    return any(token in text for token in topic_tokens)


async def fetch_news(topic: str, settings: Settings) -> list[ArticleCandidate]:
    tasks = []
    per_provider = max(3, settings.max_articles // 2)
    if settings.tavily_api_key:
        tasks.append(TavilyProvider(settings.tavily_api_key, settings.request_timeout_seconds).search(topic, per_provider))
    if settings.gnews_api_key:
        tasks.append(GNewsProvider(settings.gnews_api_key, settings.request_timeout_seconds).search(topic, per_provider))

    if not tasks:
        return sample_articles(topic)

    articles: list[ArticleCandidate] = []
    results = await asyncio.gather(*tasks, return_exceptions=True)
    for result in results:
        if isinstance(result, Exception):
            continue
        articles.extend(result)

    relevant_articles = [article for article in articles if _is_relevant(article, topic)]
    return relevant_articles or sample_articles(topic)
