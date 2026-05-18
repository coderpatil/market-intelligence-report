from fastapi import FastAPI

from app.routes.analyze import router as analyze_router

app = FastAPI(
    title="Market Intelligent",
    version="0.1.0",
    description="News TL;DR and scenario analysis agent. Informational analysis only.",
)

app.include_router(analyze_router)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}

