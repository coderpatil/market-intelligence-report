from __future__ import annotations

from datetime import timedelta
from difflib import SequenceMatcher
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from app.schemas.article import ArticleCandidate

TRACKING_PARAMS = {
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "gclid",
    "fbclid",
    "mc_cid",
    "mc_eid",
}

STOPWORDS = {"the", "a", "an", "to", "for", "of", "and", "on", "in", "with", "at", "by"}


def canonicalize_url(url: str) -> str:
    parsed = urlparse(url)
    clean_qs = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if key not in TRACKING_PARAMS
    ]
    netloc = parsed.netloc.lower().removeprefix("www.")
    path = parsed.path.rstrip("/") or "/"
    return urlunparse((parsed.scheme.lower(), netloc, path, "", urlencode(clean_qs), ""))


def source_domain(url: str) -> str:
    return urlparse(url).netloc.lower().removeprefix("www.")


def normalize_title(title: str) -> str:
    tokens: list[str] = []
    for raw in title.lower().replace("|", " ").replace("-", " ").split():
        token = "".join(ch for ch in raw if ch.isalnum())
        if token and token not in STOPWORDS:
            tokens.append(token)
    return " ".join(tokens)


def is_duplicate(left: ArticleCandidate, right: ArticleCandidate) -> bool:
    if canonicalize_url(str(left.url)) == canonicalize_url(str(right.url)):
        return True

    title_similarity = SequenceMatcher(
        None, normalize_title(left.title), normalize_title(right.title)
    ).ratio()
    if title_similarity < 0.88:
        return False

    if left.published_at and right.published_at:
        return abs(left.published_at - right.published_at) <= timedelta(days=2)
    return True


def choose_representative(articles: list[ArticleCandidate]) -> ArticleCandidate:
    return sorted(
        articles,
        key=lambda article: (
            bool(article.full_text),
            len(article.full_text or article.snippet or article.description or ""),
            article.retrieval_score or 0,
        ),
        reverse=True,
    )[0]


def deduplicate_articles(articles: list[ArticleCandidate]) -> list[ArticleCandidate]:
    clusters: list[list[ArticleCandidate]] = []
    for article in articles:
        article.source_domain = article.source_domain or source_domain(str(article.url))
        article.canonical_url = article.canonical_url or canonicalize_url(str(article.url))

        for cluster in clusters:
            if any(is_duplicate(article, existing) for existing in cluster):
                cluster.append(article)
                break
        else:
            clusters.append([article])

    return [choose_representative(cluster) for cluster in clusters]

