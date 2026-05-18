# News Daily Summary / Market Intelligence Agent

AI-powered market intelligence and scenario analysis for recent news coverage. The backend accepts a topic, retrieves recent articles from multiple providers, deduplicates them, analyzes the source narratives with a role-based LangGraph workflow, returns a structured JSON report, and can email the final report as a polished HTML template.

This is an **analysis product**, not a trading product. It is designed to summarize evidence, compare narratives, and surface risks. It must not provide buy/sell recommendations, target prices, or financial advice.


## Report Preview

![Brillio market intelligence report preview](docs/assets/brillio-report-preview.png)

## What This Project Does

Given a request like:

```json
{
  "topic": "Brillio",
  "recipientEmail": "analyst@example.com"
}
```

The system:

1. Fetches recent news for the topic from Tavily and GNews.
2. Normalizes provider-specific payloads into a shared article schema.
3. Filters weak/off-topic results and deduplicates articles.
4. Runs a role-based LangGraph workflow:
   - researcher
   - analyst
   - editor
   - email sender
5. Uses OpenAI structured outputs to produce schema-valid intelligence.
6. Falls back to deterministic article-grounded analysis if OpenAI is unavailable.
7. Returns JSON from the API.
8. Optionally emails the report using SMTP/Brevo.

## Current Tech Stack

- Backend: Python + FastAPI
- Workflow orchestration: LangGraph
- LLM: OpenAI Responses API with structured output parsing
- News providers: Tavily + GNews
- Email: SMTP, tested with Brevo
- Validation: Pydantic v2
- Optional persistence: PostgreSQL via SQLAlchemy model scaffolding
- Tests: pytest
- Linting: Ruff

## Repository Structure

```text
backend/
  app/
    agents/
      market_graph.py          # LangGraph workflow and role nodes
    core/
      config.py                # .env loading and runtime settings
    db/
      base.py                  # SQLAlchemy base
      session.py               # Optional DB session setup
    llm/
      policy.py                # Global analysis policy constants
      report_generator.py      # OpenAI structured-output report generation
    models/
      report.py                # Optional persisted report model
    routes/
      analyze.py               # POST /analyze API route
    schemas/
      analysis.py              # API request/response schemas
      article.py               # Article and article-insight schemas
    services/
      analysis_service.py      # Deterministic fallback analysis
      email_service.py         # Text + HTML email rendering and SMTP send
      news_providers.py        # Tavily/GNews provider adapters
      report_repository.py     # Optional report persistence
    utils/
      dedup.py                 # URL/title deduplication helpers
  tests/
    test_analyze.py
    test_dedup.py
docs/
  brillio-email-report.md      # Brillio sample report with embedded HTML
```

## LangGraph Workflow

The main workflow is defined in `backend/app/agents/market_graph.py`.

```text
fetch_news
  -> deduplicate
  -> researcher
  -> analyst
  -> editor
  -> email_sender
```

### Node Responsibilities

`fetch_news`
: Calls Tavily and GNews, normalizes results into `ArticleCandidate`, applies provider error fallback, and limits article count.

`deduplicate`
: Removes duplicate articles using canonical URLs and title similarity.

`researcher`
: Extracts article-level summaries, source framing, sentiment signals, bull/bear points, and risks.

`analyst`
: Calls OpenAI through the Responses API and asks for a schema-valid `AnalyzeResponse`. If OpenAI fails, it falls back to deterministic synthesis from researcher insights.

`editor`
: Enforces guardrails, fills missing risks/citations, sets the disclaimer, and prepares the final response.

`email_sender`
: If `recipientEmail` is present in the API body, sends the final edited report as a multipart email with plain-text and HTML versions.

## Guardrails

The product must follow these rules:

- No buy/sell recommendations.
- No stock predictions.
- No target prices or expected returns.
- Always include risks.
- Always include balanced bull and bear cases.
- Always include citations/source URLs.
- Always return structured JSON.
- Treat source coverage as evidence, not certainty.

The response includes this disclaimer:

```text
For informational market analysis only. Not financial advice and not a recommendation to buy or sell securities.
```

## API

### Health Check

```http
GET /health
```

Response:

```json
{
  "status": "ok"
}
```

### Analyze Topic

```http
POST /analyze
```

Request body:

```json
{
  "topic": "Tesla",
  "recipientEmail": "analyst@example.com"
}
```

`recipientEmail` is optional. If omitted, the report is returned as JSON but no email is sent.

Response shape:

```json
{
  "topic": "",
  "tldr": "",
  "sentiment": "positive | neutral | negative | mixed",
  "bullCase": [],
  "bearCase": [],
  "risks": [],
  "scenarioOutlook": {
    "upside": [],
    "base": [],
    "downside": []
  },
  "sourceComparison": {
    "consensus": [],
    "divergences": [],
    "source_domains": []
  },
  "citations": [],
  "emailSent": false,
  "emailRecipient": null,
  "emailError": null,
  "disclaimer": ""
}
```

## Local Setup

Create a virtual environment:

```bash
cd "/Users/patil/Desktop/work/projects/news-daily-summery"
python3 -m venv .venv
source .venv/bin/activate
```

Install dependencies once:

```bash
pip install -e ".[dev]"
```

You do **not** need to run `pip install -e ".[dev]"` every time. Run it only after creating a new `.venv` or changing dependencies in `pyproject.toml`.

Start the app:

```bash
uvicorn app.main:app --app-dir backend --reload --log-level info
```

Open API docs:

```text
http://127.0.0.1:8000/docs
```

Important: `/analyze` is a POST API, not a browser page. Use `/docs`, curl, Postman, or another API client.

## Environment Variables

Create `.env` in the project root. Do not commit `.env`.

```bash
APP_ENV=local

# OpenAI
OPENAI_API_KEY=your-openai-key
OPENAI_MODEL=gpt-4.1-mini

# News providers
TAVILY_API_KEY=your-tavily-key
GNEWS_API_KEY=your-gnews-key

# Optional PostgreSQL persistence
DATABASE_URL=

# SMTP email delivery, Brevo example
SMTP_HOST=smtp-relay.brevo.com
SMTP_PORT=587
SMTP_USERNAME=your-brevo-smtp-login
SMTP_PASSWORD=your-brevo-smtp-key
SMTP_SENDER=your-verified-sender@example.com
SMTP_USE_TLS=true

# Runtime settings
REQUEST_TIMEOUT_SECONDS=30
MAX_ARTICLES=10
```

`backend/app/core/config.py` loads `.env` from the project root explicitly, so config does not depend on the directory where `uvicorn` is started. During local development, the project `.env` is preferred over stale exported shell variables.

## Email Setup

The email service sends multipart email:

- plain-text fallback
- HTML report template

For Brevo:

1. Create or regenerate an SMTP key.
2. Set `SMTP_HOST=smtp-relay.brevo.com`.
3. Set `SMTP_PORT=587`.
4. Set `SMTP_USERNAME` to the Brevo SMTP login.
5. Set `SMTP_PASSWORD` to the Brevo SMTP key.
6. Set `SMTP_SENDER` to a verified sender email.
7. If Brevo SMTP IP blocking is active, authorize your current public IP.

The API response tells you what happened:

```json
{
  "emailSent": true,
  "emailRecipient": "analyst@example.com",
  "emailError": null
}
```

If `emailSent` is true but the email does not arrive, check spam/promotions and your email provider logs. If using Brevo, check transactional logs, blocked contacts, blocked domains, and sender verification.

## Example curl Requests

Analyze without email:

```bash
curl -X POST http://127.0.0.1:8000/analyze \
  -H "Content-Type: application/json" \
  -d '{"topic":"Brillio"}'
```

Analyze and email:

```bash
curl -X POST http://127.0.0.1:8000/analyze \
  -H "Content-Type: application/json" \
  -d '{"topic":"Brillio","recipientEmail":"analyst@example.com"}'
```

## Development Checks

Run tests:

```bash
pytest -q
```

Run lint:

```bash
ruff check backend
```

Both should pass before pushing changes.

## Why Reports Used To Look Generic

OpenAI structured output initially failed because the response schema used `HttpUrl` for citation URLs. That produced a JSON Schema `format: uri`, which the OpenAI structured-output validator rejected. The app then fell back to deterministic analysis, which made reports look similar.

The fix was to use plain strings for citation URLs in the API response schema:

```python
class Citation(BaseModel):
    title: str
    url: str
    source_domain: str | None = None
```

The fallback analyzer was also updated to ground bullets in article titles and snippets instead of generic market phrases.

## Current Limitations

- The app is currently synchronous from the API user’s perspective. Long provider or LLM calls can make `/analyze` take several seconds.
- PostgreSQL persistence is scaffolded but not fully productionized with migrations.
- Email logs are basic terminal logs plus `emailSent/emailError` in the API response.
- No frontend UI exists yet beyond FastAPI Swagger docs.
- News quality depends on provider coverage and free/paid plan limitations.
- Some topics may have sparse or noisy coverage. The app attempts relevance filtering but source quality still matters.

## Security Notes

- Never commit `.env`.
- Regenerate any SMTP or API key that was pasted into chat, logs, screenshots, or Git.
- Use restricted API keys where possible.
- Keep sender verification and authorized IP settings current in Brevo or your SMTP provider.

## Sample HTML Email

See [docs/brillio-email-report.md](docs/brillio-email-report.md) for a Brillio sample report and the embedded HTML email template.
