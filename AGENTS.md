# Market Intelligence Agent (News TL;DR + Scenario Analysis)

## Objective
Build an AI system that:
- Fetches news from multiple sources
- Summarizes and analyzes articles
- Compares narratives
- Generates structured insights (NOT predictions)

## Workflow
User Input → Fetch News → Deduplicate → Summarize → Compare → Generate Insights

## Tech Stack
- Backend: Python + FastAPI
- Workflow: LangGraph
- LLM: OpenAI
- News APIs: Tavily + GNews
- DB: PostgreSQL

## API
POST /analyze
{
  "topic": "Tesla"
}

## Output
{
  "topic": "",
  "tldr": "",
  "sentiment": "",
  "bullCase": [],
  "bearCase": [],
  "risks": [],
  "scenarioOutlook": {},
  "sourceComparison": {}
}

## Key Rules
- No stock predictions
- No financial advice
- Always include risks + balanced view

## Architecture
backend/
  app/
    routes/
    services/
    agents/
    models/
    db/

## Phases
1. Fetch news
2. Summarize
3. Analyze
4. Compare
5. Store + UI

## Principle
APIs fetch data.
Agent creates intelligence.
