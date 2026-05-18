from sqlalchemy.orm import Session

from app.models.report import AnalysisReport
from app.schemas.analysis import AnalyzeResponse
from app.schemas.article import ArticleCandidate


def store_report(
    db: Session | None,
    topic: str,
    articles: list[ArticleCandidate],
    report: AnalyzeResponse,
) -> None:
    if db is None:
        return

    record = AnalysisReport(
        topic=topic,
        raw_articles=[article.model_dump(mode="json") for article in articles],
        report=report.model_dump(mode="json"),
    )
    db.add(record)
    db.commit()

