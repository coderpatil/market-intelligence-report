from sqlalchemy.orm import Session

from fastapi import APIRouter, Depends

from app.agents.market_graph import run_market_analysis_state
from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.schemas.analysis import AnalyzeRequest, AnalyzeResponse
from app.services.report_repository import store_report

router = APIRouter(tags=["analysis"])


@router.post("/analyze", response_model=AnalyzeResponse)
async def analyze(
    request: AnalyzeRequest,
    settings: Settings = Depends(get_settings),
    db: Session | None = Depends(get_db),
) -> AnalyzeResponse:
    topic = request.topic.strip()
    state = await run_market_analysis_state(topic, settings, request.recipientEmail)
    report = state["report"]
    store_report(db, topic, state.get("deduped_articles", []), report)
    return report
