from datetime import UTC, datetime

from app.schemas.article import ArticleCandidate
from app.utils.dedup import canonicalize_url, deduplicate_articles


def test_canonicalize_url_removes_tracking_params() -> None:
    url = "https://www.example.com/story/?utm_source=x&id=123"

    assert canonicalize_url(url) == "https://example.com/story?id=123"


def test_deduplicate_articles_clusters_similar_titles() -> None:
    first = ArticleCandidate(
        provider="manual",
        title="Tesla demand narrative improves after product update",
        url="https://example.com/story",
        snippet="short",
        published_at=datetime(2026, 5, 13, tzinfo=UTC),
    )
    second = ArticleCandidate(
        provider="manual",
        title="Tesla demand narrative improves after product update",
        url="https://example.org/story",
        full_text="longer article body",
        published_at=datetime(2026, 5, 13, tzinfo=UTC),
    )

    deduped = deduplicate_articles([first, second])

    assert len(deduped) == 1
    assert str(deduped[0].url) == "https://example.org/story"

