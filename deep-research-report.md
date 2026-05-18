# Market Intelligence and Scenario Analysis Agent

## Executive summary

This MVP should be built as an **analysis system**, not a prediction engine and not an investment-advice tool. The product goal is to take a company, sector, or topic such as `Tesla`, collect recent coverage from at least two independent news sources, normalize and deduplicate the articles, selectively fetch full text where it materially improves quality, run structured LLM extraction over each article, compare source narratives, and emit a single report with a TL;DR, sentiment, risks, bull case, bear case, scenario outlook, and source citations. For the first serious implementation, the most practical stack is **FastAPI + LangGraph + OpenAI Responses API with Structured Outputs + PostgreSQL + Celery/Redis**, with **Tavily** as the primary retrieval and extraction layer, **GNews** as the primary structured news API, and **NewsAPI** only as a development-time fallback because its free Developer plan is explicitly limited to development/testing and is not allowed in staging or production. OpenAI’s official guidance now recommends the Responses API for new projects, and Structured Outputs are the safest way to force schema-valid JSON. citeturn16view1turn2view4turn29view3turn10view0turn4view4

The guiding design principle for Codex should be: **retrieve broadly, fetch deeply only when needed, analyze with strict schemas, and persist every intermediate artifact**. Tavily is strong because it supports web search plus URL extraction, date filters, source include/exclude controls, `topic` values including `news` and `finance`, a free 1,000-credit/month tier, and clear rate-limit semantics with `429` and `retry-after`. GNews is strong because it gives a structured article feed with metadata and paid full-content access, but its free plan has a 12-hour delay, truncates article content, limits users to 100 requests/day, and cannot be used commercially. NewsAPI is broad and well documented, but its free Developer plan has a 24-hour delay, 100 requests/day, is development-only, and does not provide full article content on any plan. citeturn22view0turn2view1turn19view1turn19view3turn8view5turn23view1turn4view5turn10view0turn10view1turn24view0

The architecture below is written so it can be handed directly to Codex as a repository-level instruction document. Code snippets are intentionally paste-ready, but they are still a design baseline, not a drop-in finished product.

## Product scope and non-functional guardrails

The product should answer questions like “What changed around Tesla in the last week?”, “What are the main risks surfacing in current coverage?”, and “What is the current bull versus bear framing across sources?” It should **not** say “buy,” “sell,” “target price,” “expected return,” or any deterministic market forecast. Every generated report should include a short disclaimer such as: `For informational analysis only. Not financial advice or a recommendation to buy or sell securities.`

The system contract for Codex should be expressed like this:

```md
You are implementing an analysis product, not a trading product.

Hard rules:
- Never generate buy/sell recommendations.
- Never claim certainty about future price movements.
- Always include opposing viewpoints when evidence supports them.
- Always expose source URLs used for the report.
- Always persist raw provider payloads for debugging.
- Always return valid JSON from LLM nodes by using Structured Outputs or schema validation.
- Prefer async job execution over long-lived synchronous request handling.
- Treat provider rate limits and free-tier restrictions as first-class product constraints.
```

The operational success criteria for the MVP should be modest and measurable. A good baseline is: at least **two unique source domains** in each completed report, at least **five deduplicated articles** when enough coverage exists, schema-valid report JSON on every successful run, and graceful degradation when one provider fails. Recommendations such as target latency or SLO targets are design decisions, but the queue, persistence, and observability choices should be shaped by provider rate limits and API restrictions that are documented by the vendors. Tavily documents request-per-minute limits by key type and returns `retry-after` on `429`; GNews documents daily quota and requests-per-second limits; OpenAI documents org- and project-level model-specific rate limits using metrics like RPM and TPM. citeturn2view1turn8view5turn16view0

A good LLM abstraction for the MVP is one primary adapter:

```python
# backend/app/llm/client.py
from openai import OpenAI

def get_openai_client(api_key: str) -> OpenAI:
    return OpenAI(api_key=api_key)
```

and one policy object:

```python
# backend/app/llm/policy.py
DEFAULT_MODEL = "gpt-4.1"
ALLOWED_OUTPUT_MODE = "structured"
REPORT_DISCLAIMER = (
    "For informational market analysis only. Not financial advice "
    "and not a recommendation to buy or sell."
)
```

OpenAI’s official docs recommend the Responses API for new projects, and the Structured Outputs guide shows both schema-constrained output and the Python SDK `client.responses.parse(..., text_format=MyPydanticModel)` flow, which is exactly what this product wants for deterministic downstream parsing. citeturn16view1turn2view4turn29view3

## Source strategy and ingestion contract

The source priority for this MVP should be **Tavily first, GNews second, NewsAPI third**, with a small abstraction layer so that additional providers can be slotted in later without changing the graph. Tavily is best used both for search and for selective extraction. GNews is best used for broad structured article retrieval. NewsAPI is useful for local development and evaluation, but its free plan should not be treated as deployable production infrastructure. citeturn22view0turn23view0turn10view0turn4view4

| Provider | Recommended role | Free/dev tier facts | Production caveats | Native response shape to expect | Docs |
|---|---|---|---|---|---|
| Tavily | Primary retrieval and selective content extraction | 1,000 free API credits/month; development keys at 100 RPM; basic search costs 1 credit and advanced search costs 2 credits | Cost grows with advanced search/extract; not a pure fixed-catalog news feed | `query`, `results[] {title, url, content, score, raw_content?}`, `response_time`, `usage` | citeturn22view0turn2view1turn7view0turn8view0 |
| GNews | Primary structured news API | Free tier: 100 requests/day, up to 10 returned articles/request, 12-hour delay, 30 days history; free plan content truncated | Free tier cannot be used commercially; full content and real time require paid plan | `totalArticles`, `articles[] {id, title, description, content, url, image, publishedAt, lang, source{...}}` | citeturn23view1turn4view5turn8view4turn8view5 |
| NewsAPI | Dev/test fallback and evaluation data | Developer plan: 100 requests/day, 24-hour delay, up to one month old search, development/testing only | Explicitly not allowed in staging or production on Developer plan; no full content in search results | `status`, `totalResults`, `articles[] {source, author, title, description, url, urlToImage, publishedAt, content}` | citeturn10view0turn4view4turn5view0turn10view1 |
| TheNewsAPI | Optional later alternative if you want a real-time free tier | Free tier: 100 requests/day, real-time headlines/top stories, 3 articles/request | Not part of initial priority set; evaluate coverage quality before adoption | Headlines/top stories oriented JSON shapes | citeturn25view1 |
| NewsAPI.ai | Optional later alternative when you need enrichment and event data | Free plan includes 2,000 searches; paid plans add deep archive and enrichment | Rich but more expensive and broader than MVP needs | Full content plus events, entities, sentiment-rich outputs | citeturn26view0turn26view1 |

The internal ingestion contract should normalize every provider into a single model before any graph node uses it:

```python
# backend/app/schemas/article.py
from datetime import datetime
from pydantic import BaseModel, HttpUrl, Field
from typing import Optional, Literal, Any

ProviderName = Literal["tavily", "gnews", "newsapi", "thenewsapi", "manual"]

class ArticleCandidate(BaseModel):
    provider: ProviderName
    external_id: Optional[str] = None
    title: str
    description: Optional[str] = None
    snippet: Optional[str] = None
    full_text: Optional[str] = None
    url: HttpUrl
    canonical_url: Optional[HttpUrl] = None
    source_name: Optional[str] = None
    source_domain: Optional[str] = None
    author: Optional[str] = None
    language: Optional[str] = None
    country: Optional[str] = None
    published_at: Optional[datetime] = None
    image_url: Optional[HttpUrl] = None
    provider_payload: dict[str, Any] = Field(default_factory=dict)
    retrieval_score: Optional[float] = None
    fetch_strategy: Literal["snippet_only", "selective_full_text", "full_text"] = "snippet_only"
```

A good search configuration for Tavily is `topic="news"` or `topic="finance"` for topic queries, `search_depth="basic"` for the first pass, `include_domains` for targeted trusted sources when needed, and `start_date`/`end_date` or `time_range` for recency control. The docs explicitly expose these parameters and describe the result object, including query-related `content`, optional `raw_content`, and a relevance `score`. citeturn19view1turn19view3turn19view4turn7view0turn8view1

The article-fetching strategy should be **snippet first, selective full text second**. In practice, that means:
- Use Tavily/GNews/NewsAPI snippets to rank and dedupe all candidates.
- Fetch full text only for the top **three to five** articles after deduplication.
- Always fetch full text when the snippet is truncated, when two sources conflict materially, when a risk claim seems important, or when the article is selected as a representative for the final report.
- Prefer **Tavily Extract** for URL content extraction because it already returns cleaned content and supports query-guided reranking of chunks.
- Use direct publisher fetch only as a fallback, and only when your legal/ToS review allows it.

That policy follows directly from the providers’ data shapes. Tavily has both search and extract APIs, and its extract API can rerank chunks by query intent. GNews free-plan `content` is truncated. NewsAPI’s own docs say they do not provide full article content with search results and recommend that developers fetch the article HTML themselves if they need it. citeturn8view2turn8view3turn20view4turn10view1

These are the provider-native shapes Codex should expect to normalize:

```json
{
  "tavily": {
    "query": "Tesla news",
    "results": [
      {
        "title": "Tesla cuts prices in Europe",
        "url": "https://example.com/article",
        "content": "Relevant passage ...",
        "score": 0.88,
        "raw_content": null
      }
    ],
    "response_time": 1.2,
    "usage": { "credits": 1 }
  }
}
```

```json
{
  "gnews": {
    "totalArticles": 42,
    "articles": [
      {
        "id": "abc123",
        "title": "Tesla cuts prices in Europe",
        "description": "Short summary",
        "content": "Truncated or full depending on plan",
        "url": "https://example.com/article",
        "publishedAt": "2026-05-13T12:00:00Z",
        "source": {
          "id": "source-id",
          "name": "Reuters",
          "url": "https://www.reuters.com",
          "country": "us"
        }
      }
    ]
  }
}
```

```json
{
  "newsapi": {
    "status": "ok",
    "totalResults": 42,
    "articles": [
      {
        "source": { "id": "reuters", "name": "Reuters" },
        "author": "Jane Doe",
        "title": "Tesla cuts prices in Europe",
        "description": "Short summary",
        "url": "https://example.com/article",
        "urlToImage": "https://example.com/image.jpg",
        "publishedAt": "2026-05-13T12:00:00Z",
        "content": "Unformatted content, truncated"
      }
    ]
  }
}
```

The deduplication contract should run **after normalization and before full-text fetch**. The fastest useful MVP heuristic is to canonicalize URLs, cluster by title similarity plus publication-time proximity, and then choose one representative per duplicate cluster based on a deterministic sort order that prefers fuller content and higher-quality domains.

```python
# backend/app/utils/dedup.py
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from typing import Iterable
from urllib.parse import urlparse, urlunparse, parse_qsl, urlencode

TRACKING_PARAMS = {
    "utm_source", "utm_medium", "utm_campaign", "utm_term", "utm_content",
    "gclid", "fbclid", "mc_cid", "mc_eid"
}
STOPWORDS = {
    "the", "a", "an", "to", "for", "of", "and", "on", "in", "with", "at", "by"
}

@dataclass
class DedupArticle:
    title: str
    url: str
    source_domain: str | None
    published_at: datetime | None
    snippet: str | None
    full_text: str | None

def canonicalize_url(url: str) -> str:
    p = urlparse(url)
    clean_qs = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if k not in TRACKING_PARAMS]
    netloc = p.netloc.lower().replace("www.", "")
    path = p.path.rstrip("/") or "/"
    return urlunparse((p.scheme.lower(), netloc, path, "", urlencode(clean_qs), ""))

def normalize_title(title: str) -> str:
    tokens = []
    for raw in title.lower().replace("|", " ").replace("-", " ").split():
        token = "".join(ch for ch in raw if ch.isalnum())
        if token and token not in STOPWORDS:
            tokens.append(token)
    return " ".join(tokens)

def jaccard(a: set[str], b: set[str]) -> float:
    if not a and not b:
        return 1.0
    return len(a & b) / max(1, len(a | b))

def title_similarity(a: str, b: str) -> float:
    na, nb = normalize_title(a), normalize_title(b)
    tok_a, tok_b = set(na.split()), set(nb.split())
    return max(
        SequenceMatcher(None, na, nb).ratio(),
        jaccard(tok_a, tok_b)
    )

def are_probable_duplicates(left: DedupArticle, right: DedupArticle) -> bool:
    if canonicalize_url(left.url) == canonicalize_url(right.url):
        return True

    sim = title_similarity(left.title, right.title)
    if sim < 0.88:
        return False

    if left.published_at and right.published_at:
        delta = abs(left.published_at - right.published_at)
        if delta > timedelta(hours=36):
            return False

    # Prefer to check snippet overlap when titles are close but not identical.
    if left.snippet and right.snippet:
        s_left = set(normalize_title(left.snippet[:200]).split())
        s_right = set(normalize_title(right.snippet[:200]).split())
        if jaccard(s_left, s_right) < 0.35 and sim < 0.94:
            return False

    return True

def representative_score(a: DedupArticle) -> tuple[int, int, int]:
    return (
        1 if a.full_text else 0,
        len(a.full_text or a.snippet or ""),
        1 if a.source_domain and "." in a.source_domain else 0
    )

def deduplicate(articles: Iterable[DedupArticle]) -> tuple[list[DedupArticle], list[list[int]]]:
    out: list[DedupArticle] = []
    clusters: list[list[int]] = []
    items = list(articles)

    for idx, article in enumerate(items):
        matched_cluster = None
        for c_idx, cluster in enumerate(clusters):
            rep = out[c_idx]
            if are_probable_duplicates(rep, article):
                matched_cluster = c_idx
                cluster.append(idx)
                if representative_score(article) > representative_score(rep):
                    out[c_idx] = article
                break

        if matched_cluster is None:
            out.append(article)
            clusters.append([idx])

    return out, clusters
```

For Codex, the important behavioral note is this: **do not dedupe cross-publication coverage of the same event too aggressively**. Reuters and the Financial Times writing about the same Tesla price cut are different inputs. Reuters syndicated copies on Yahoo/other portals are the ones you want clustered away.

## System architecture and repository contract

The orchestration layer should use LangGraph because this workflow is a state machine with partial failures, typed state, and an obvious need for resumability. LangGraph’s official model is a `StateGraph` whose nodes follow the signature `State -> Partial<State>`, and the graph must be compiled before execution; its built-in persistence model uses checkpoints keyed by `thread_id`, which is a good fit for long-running job state and debugging. citeturn28view0turn27view0turn27view1

```mermaid
flowchart TD
    A[Client POST /api/v1/analyze] --> B[FastAPI API]
    B --> C[Create job row in Postgres]
    C --> D[Queue task to Celery]
    D --> E[LangGraph workflow]

    E --> F1[Tavily Search]
    E --> F2[GNews Search]
    E --> F3[NewsAPI Search Optional]

    F1 --> G[Normalize provider payloads]
    F2 --> G
    F3 --> G

    G --> H[Deduplicate and rank]
    H --> I{Need full text?}
    I -->|Yes| J[Tavily Extract or controlled site fetch]
    I -->|No| K[Use snippet-only path]

    J --> L[Per-article structured extraction]
    K --> L

    L --> M[Cross-source comparison]
    M --> N[Bull Bear Risk Scenario synthesis]
    N --> O[Persist report and article signals]
    O --> P[Client GET /api/v1/jobs/{id}]
    O --> Q[Client GET /api/v1/reports/{id}]

    B --> R[Metrics and tracing]
    E --> R
    O --> R
```

The backend layout should be explicit enough that Codex cannot collapse concerns into `main.py` chaos:

```text
market-intelligence-agent/
  backend/
    app/
      main.py
      core/
        config.py
        logging.py
        errors.py
        security.py
        openai_client.py
        celery_app.py
      api/
        deps.py
        v1/
          analyze.py
          jobs.py
          reports.py
          health.py
      db/
        session.py
        models.py
        migrations/
      schemas/
        analyze.py
        article.py
        report.py
        job.py
        llm.py
      providers/
        base.py
        tavily.py
        gnews.py
        newsapi.py
      services/
        ingestion.py
        ranking.py
        fetch_fulltext.py
        dedup.py
        report_store.py
      graph/
        state.py
        workflow.py
        nodes/
          collect_news.py
          dedupe_rank.py
          fetch_text.py
          extract_article.py
          compare_sources.py
          generate_report.py
          persist.py
        prompts/
          summarize.py
          sentiment.py
          risks.py
          scenario.py
      tasks/
        analyze_topic.py
      utils/
        url.py
        time.py
        text.py
        ids.py
    tests/
      unit/
      integration/
      fixtures/
    Dockerfile.api
    Dockerfile.worker
    requirements.txt
  infra/
    docker-compose.yml
    prometheus.yml
  .env.example
  README.md
  AGENTS.md
```

The file responsibility contract should be rigid:

| Path | Responsibility |
|---|---|
| `core/config.py` | Read environment variables, validate settings, expose typed settings singleton |
| `providers/*.py` | Only provider-specific HTTP requests and payload normalization |
| `services/ingestion.py` | Fan out to configured providers, merge responses, enforce provider quotas and fallback logic |
| `services/fetch_fulltext.py` | Selective extraction policy and controlled URL fetching |
| `graph/state.py` | Typed graph state, reducer annotations if needed |
| `graph/nodes/*.py` | Pure or mostly-pure node functions returning `Partial[State]` |
| `graph/prompts/*.py` | Prompt templates only; no network I/O |
| `tasks/analyze_topic.py` | Celery task entrypoint that invokes the compiled graph |
| `api/v1/*.py` | Thin HTTP adapters calling service/task layer |
| `db/models.py` | SQLAlchemy models mapped closely to DDL |
| `schemas/*.py` | Pydantic request/response models and LLM output schemas |
| `tests/unit` | Deterministic pure-function tests |
| `tests/integration` | API + DB + provider-mock + queue integration tests |

The OpenAI and LangGraph glue should be small and explicit:

```python
# backend/app/graph/state.py
from typing import TypedDict, Literal, Optional, Any
from backend.app.schemas.article import ArticleCandidate

JobStatus = Literal["queued", "running", "succeeded", "failed", "partial"]

class MarketState(TypedDict, total=False):
    job_id: str
    topic: str
    time_window: str
    country: str
    language: str
    requested_sources: list[str]

    raw_provider_payloads: dict[str, Any]
    candidates: list[ArticleCandidate]
    deduped_articles: list[ArticleCandidate]
    fetch_targets: list[ArticleCandidate]
    analyzed_articles: list[dict[str, Any]]

    source_comparison: dict[str, Any]
    report: dict[str, Any]

    warnings: list[str]
    errors: list[str]
    status: JobStatus
```

```python
# backend/app/graph/workflow.py
from langgraph.graph import START, END, StateGraph
from backend.app.graph.state import MarketState
from backend.app.graph.nodes.collect_news import collect_news_node
from backend.app.graph.nodes.dedupe_rank import dedupe_rank_node
from backend.app.graph.nodes.fetch_text import fetch_text_node, needs_fetch_router
from backend.app.graph.nodes.extract_article import extract_article_node
from backend.app.graph.nodes.compare_sources import compare_sources_node
from backend.app.graph.nodes.generate_report import generate_report_node
from backend.app.graph.nodes.persist import persist_node

def build_graph(checkpointer=None):
    g = StateGraph(MarketState)
    g.add_node("collect_news", collect_news_node)
    g.add_node("dedupe_rank", dedupe_rank_node)
    g.add_node("fetch_text", fetch_text_node)
    g.add_node("extract_article", extract_article_node)
    g.add_node("compare_sources", compare_sources_node)
    g.add_node("generate_report", generate_report_node)
    g.add_node("persist", persist_node)

    g.add_edge(START, "collect_news")
    g.add_edge("collect_news", "dedupe_rank")
    g.add_conditional_edges("dedupe_rank", needs_fetch_router, {
        "fetch_text": "fetch_text",
        "extract_article": "extract_article",
    })
    g.add_edge("fetch_text", "extract_article")
    g.add_edge("extract_article", "compare_sources")
    g.add_edge("compare_sources", "generate_report")
    g.add_edge("generate_report", "persist")
    g.add_edge("persist", END)

    return g.compile(checkpointer=checkpointer)
```

## LangGraph workflow and prompt pack

The node design should optimize for **deterministic typed state**, **small side effects**, and **recoverability**. LangGraph’s state model and checkpointing make it sensible to keep nodes fairly focused and have each return only the fields it changed. citeturn28view0turn27view0

| Node | Inputs | Outputs | Core behavior | Failure behavior |
|---|---|---|---|---|
| `collect_news` | `topic`, `time_window`, `country`, `language`, `requested_sources` | `raw_provider_payloads`, `candidates`, `warnings`, `status` | Query Tavily + GNews (+ NewsAPI optional), normalize payloads into `ArticleCandidate` | If one provider fails, continue and append warning; fail only if all providers fail |
| `dedupe_rank` | `candidates` | `deduped_articles`, `fetch_targets`, `warnings` | Canonicalize URLs, dedupe, sort by relevance/recency/content quality, select top N for fetch | If no articles remain, mark partial and emit empty-report stub |
| `fetch_text` | `fetch_targets`, `topic` | `deduped_articles`, `warnings` | For selected articles, fetch full text via Tavily Extract or controlled site fetch | Timeout per URL; preserve snippet-only article on failure |
| `extract_article` | `deduped_articles`, `topic` | `analyzed_articles`, `warnings` | Call OpenAI structured output schema for each article or in small batches | Per-article retry; on repeated failure, store fallback heuristic summary |
| `compare_sources` | `analyzed_articles` | `source_comparison` | Extract common themes, conflicting narratives, consensus and source-outlier notes | If fewer than 2 sources, mark comparison as low confidence |
| `generate_report` | `topic`, `analyzed_articles`, `source_comparison` | `report` | Generate TL;DR, sentiment, bull/bear, risks, scenarios, disclaimer, sources | If synthesis fails, build deterministic fallback from article signals |
| `persist` | `job_id`, upstream outputs | `status` | Save job, articles, signals, report, and job status transitions | If persistence fails, raise hard failure so task retries |

The node implementation pattern should look like this:

```python
# backend/app/graph/nodes/base.py
from __future__ import annotations
from typing import Callable, Any
import logging

logger = logging.getLogger(__name__)

def node_guard(node_name: str):
    def decorator(fn: Callable[..., dict[str, Any]]):
        def wrapper(state: dict[str, Any], *args, **kwargs) -> dict[str, Any]:
            try:
                return fn(state, *args, **kwargs)
            except Exception as exc:
                logger.exception("graph_node_failed", extra={"node": node_name, "job_id": state.get("job_id")})
                errors = list(state.get("errors", []))
                errors.append(f"{node_name}: {exc}")
                return {"errors": errors, "status": "partial"}
        return wrapper
    return decorator
```

```python
# backend/app/graph/nodes/collect_news.py
from backend.app.graph.nodes.base import node_guard
from backend.app.services.ingestion import collect_candidates

@node_guard("collect_news")
def collect_news_node(state):
    candidates, payloads, warnings = collect_candidates(
        topic=state["topic"],
        time_window=state.get("time_window", "7d"),
        country=state.get("country", "us"),
        language=state.get("language", "en"),
        requested_sources=state.get("requested_sources", ["tavily", "gnews"]),
    )
    return {
        "candidates": candidates,
        "raw_provider_payloads": payloads,
        "warnings": list(state.get("warnings", [])) + warnings,
        "status": "running",
    }
```

For all LLM nodes, Codex should use **Pydantic output models** and `client.responses.parse(...)`. OpenAI’s Structured Outputs docs show exactly this pattern and recommend it over looser JSON generation, because schema adherence is guaranteed by the feature rather than coaxed from the model by prompt wording alone. citeturn2view4turn21view0turn21view2turn29view3

```python
# backend/app/schemas/llm.py
from typing import Literal
from pydantic import BaseModel, Field

class ArticleExtraction(BaseModel):
    summary: str = Field(description="One concise paragraph summarizing the article.")
    key_facts: list[str] = Field(default_factory=list, description="Atomic factual statements grounded in the article.")
    themes: list[str] = Field(default_factory=list)
    sentiment_label: Literal["positive", "negative", "mixed", "neutral"]
    sentiment_score: float = Field(ge=-1.0, le=1.0)
    risks: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list, description="Short evidence phrases or claims from the article.")
    confidence: float = Field(ge=0.0, le=1.0)

class SourceComparison(BaseModel):
    common_themes: list[str]
    conflicting_views: list[str]
    consensus: Literal["positive", "negative", "mixed", "neutral"]
    caveats: list[str]

class FinalReport(BaseModel):
    topic: str
    tldr: str
    sentiment: Literal["positive", "negative", "mixed", "neutral"]
    bull_case: list[str]
    bear_case: list[str]
    risks: list[str]
    scenario_outlook: dict
    source_comparison: dict
    disclaimer: str
    source_urls: list[str]
```

```python
# backend/app/core/openai_client.py
from openai import OpenAI
from backend.app.schemas.llm import ArticleExtraction, SourceComparison, FinalReport

class StructuredLLM:
    def __init__(self, api_key: str, model: str = "gpt-4.1"):
        self.client = OpenAI(api_key=api_key)
        self.model = model

    def parse(self, messages: list[dict], schema):
        response = self.client.responses.parse(
            model=self.model,
            input=messages,
            text_format=schema,
        )
        return response.output_parsed
```

The prompt pack should be stored as plain templates in `graph/prompts/*.py`.

```python
# backend/app/graph/prompts/summarize.py
ARTICLE_SUMMARY_SYSTEM = """
You are a market-intelligence extraction model.

Rules:
- Use only the article metadata and article text provided.
- Do not make up facts.
- Do not give investment advice.
- Prefer concrete facts over generic commentary.
- If the article is thin, say so in `confidence` and keep `key_facts` short.
Return output that exactly matches the required schema.
""".strip()

ARTICLE_SUMMARY_USER = """
TOPIC:
{topic}

ARTICLE_METADATA:
title: {title}
source: {source_name}
published_at: {published_at}
url: {url}

ARTICLE_TEXT:
{text}
""".strip()

ARTICLE_SUMMARY_FEWSHOT = """
Example Input:
TOPIC:
Acme Motors

ARTICLE_METADATA:
title: Acme cuts EV prices in Germany
source: Reuters
published_at: 2026-04-01T10:00:00Z
url: https://example.com/a

ARTICLE_TEXT:
Acme announced 4% to 6% price cuts across key EV models in Germany and France.
Executives said the move is aimed at defending share after weaker first-quarter deliveries.

Example Output:
{
  "summary": "Acme lowered EV prices in parts of Europe to defend market share after weak deliveries.",
  "key_facts": [
    "Acme cut prices by 4% to 6% in Germany and France.",
    "Management linked the move to weaker first-quarter deliveries."
  ],
  "themes": ["pricing pressure", "competition", "demand softness"],
  "sentiment_label": "negative",
  "sentiment_score": -0.45,
  "risks": ["margin compression", "weaker demand"],
  "evidence": ["price cuts in Germany and France", "weaker first-quarter deliveries"],
  "confidence": 0.91
}
""".strip()
```

```python
# backend/app/graph/prompts/sentiment.py
SENTIMENT_SYSTEM = """
Classify sentiment for this article relative to the topic named by the user.

Interpretation guide:
- positive: article materially supports upside, improving fundamentals, or favorable developments.
- negative: article materially supports downside, deterioration, or adverse developments.
- mixed: article contains meaningful upside and downside signals together.
- neutral: article is informational and weakly directional.

Return JSON matching the schema exactly.
""".strip()
```

```python
# backend/app/graph/prompts/risks.py
RISK_SYSTEM = """
Extract only risks explicitly stated or strongly implied by the article.

Good risks:
- margin pressure
- regulatory scrutiny
- supply-chain disruption
- demand slowdown
- execution risk
- litigation risk

Bad risks:
- vague statements like "things could go wrong"
- generic investing clichés not grounded in the text

Return JSON matching the schema exactly.
""".strip()
```

```python
# backend/app/graph/prompts/scenario.py
FINAL_REPORT_SYSTEM = """
You are synthesizing a market-intelligence report from multiple analyzed articles.

Rules:
- This is analysis, not financial advice.
- Include both positive and negative cases when evidence supports them.
- Use scenario language such as "could", "if", "depends on", "likely under these conditions".
- Never use imperative investment language like "buy", "sell", "hold", or "short".
- Reflect source disagreement explicitly in source_comparison.
- The TL;DR must be 2 to 3 sentences.
Return output that exactly matches the required schema.
""".strip()

FINAL_REPORT_FEWSHOT = """
Example Input (abridged):
topic: Acme Motors
article_signals:
- pricing pressure in Europe
- new battery plant opened ahead of schedule
- regulator opens review of driver-assist claims
source_comparison:
- common themes: competition, execution
- conflicting views: some sources focus on margin pressure, others on manufacturing upside

Example Output:
{
  "topic": "Acme Motors",
  "tldr": "Acme faces near-term pressure from price cuts and regulatory review, but it also has an execution tailwind from faster manufacturing expansion. The short-term setup is mixed because operational progress and commercial pressure are arriving at the same time.",
  "sentiment": "mixed",
  "bull_case": [
    "Factory expansion could improve capacity and delivery performance.",
    "Operational execution appears stronger than in the prior quarter."
  ],
  "bear_case": [
    "Price cuts may compress margins.",
    "Regulatory scrutiny could slow product claims or launches."
  ],
  "risks": [
    "margin compression",
    "regulatory scrutiny",
    "execution risk"
  ],
  "scenario_outlook": {
    "short_term": "Likely volatile while pricing and regulatory questions are resolved.",
    "medium_term": "Depends on whether higher capacity converts into profitable deliveries.",
    "long_term": "Improves if manufacturing scale offsets competition without sustained margin erosion."
  },
  "source_comparison": {
    "common_themes": ["competition", "execution"],
    "conflicting_views": ["operational upside vs margin pressure emphasis"],
    "consensus": "mixed",
    "caveats": ["coverage is split between commercial and manufacturing lenses"]
  },
  "disclaimer": "For informational market analysis only. Not financial advice and not a recommendation to buy or sell.",
  "source_urls": ["https://example.com/a", "https://example.com/b"]
}
""".strip()
```

The best implementation choice is to **combine summarization, sentiment, and risk extraction into one per-article schema call** for cost and consistency, and then do one final synthesis call for the cross-source report. Separate prompts still belong in the repo because they make iteration easier, but production execution should favor fewer model calls.

## Storage, API surface, and asynchronous execution

PostgreSQL should be the source of truth for jobs, articles, article-level signals, and final reports. Celery’s own docs note that Redis works well as a broker for rapid transport of small messages but that large messages can congest the system, which is exactly why the queue payload should only carry `job_id` and maybe a trace ID, while article payloads and report JSON live in Postgres. Celery docs also note that if durable result persistence matters, a SQL database is often the better long-term store. citeturn30view0turn17view3

Paste-ready DDL:

```sql
-- backend/app/db/migrations/0001_init.sql
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE analysis_jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    topic TEXT NOT NULL,
    time_window TEXT NOT NULL DEFAULT '7d',
    country TEXT NOT NULL DEFAULT 'us',
    language TEXT NOT NULL DEFAULT 'en',
    requested_sources JSONB NOT NULL DEFAULT '["tavily","gnews"]'::jsonb,
    status TEXT NOT NULL CHECK (status IN ('queued', 'running', 'succeeded', 'failed', 'partial')),
    request_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    error_message TEXT,
    warning_count INT NOT NULL DEFAULT 0,
    started_at TIMESTAMPTZ,
    finished_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE articles (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL REFERENCES analysis_jobs(id) ON DELETE CASCADE,
    provider TEXT NOT NULL CHECK (provider IN ('tavily', 'gnews', 'newsapi', 'thenewsapi', 'manual')),
    external_id TEXT,
    title TEXT NOT NULL,
    description TEXT,
    snippet TEXT,
    full_text TEXT,
    url TEXT NOT NULL,
    canonical_url TEXT,
    source_name TEXT,
    source_domain TEXT,
    author TEXT,
    language TEXT,
    country TEXT,
    image_url TEXT,
    retrieval_score DOUBLE PRECISION,
    fetch_strategy TEXT NOT NULL DEFAULT 'snippet_only' CHECK (fetch_strategy IN ('snippet_only', 'selective_full_text', 'full_text')),
    published_at TIMESTAMPTZ,
    is_duplicate BOOLEAN NOT NULL DEFAULT FALSE,
    duplicate_of UUID REFERENCES articles(id) ON DELETE SET NULL,
    provider_payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX idx_articles_job_id ON articles(job_id);
CREATE INDEX idx_articles_canonical_url ON articles(canonical_url);
CREATE INDEX idx_articles_source_domain ON articles(source_domain);
CREATE INDEX idx_articles_published_at ON articles(published_at);

CREATE TABLE article_signals (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    article_id UUID NOT NULL UNIQUE REFERENCES articles(id) ON DELETE CASCADE,
    summary TEXT NOT NULL,
    key_facts JSONB NOT NULL DEFAULT '[]'::jsonb,
    themes JSONB NOT NULL DEFAULT '[]'::jsonb,
    sentiment_label TEXT NOT NULL CHECK (sentiment_label IN ('positive', 'negative', 'mixed', 'neutral')),
    sentiment_score DOUBLE PRECISION NOT NULL,
    risks JSONB NOT NULL DEFAULT '[]'::jsonb,
    evidence JSONB NOT NULL DEFAULT '[]'::jsonb,
    confidence DOUBLE PRECISION NOT NULL,
    llm_meta JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE reports (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id UUID NOT NULL UNIQUE REFERENCES analysis_jobs(id) ON DELETE CASCADE,
    topic TEXT NOT NULL,
    tldr TEXT NOT NULL,
    sentiment TEXT NOT NULL CHECK (sentiment IN ('positive', 'negative', 'mixed', 'neutral')),
    bull_case JSONB NOT NULL DEFAULT '[]'::jsonb,
    bear_case JSONB NOT NULL DEFAULT '[]'::jsonb,
    risks JSONB NOT NULL DEFAULT '[]'::jsonb,
    scenario_outlook JSONB NOT NULL DEFAULT '{}'::jsonb,
    source_comparison JSONB NOT NULL DEFAULT '{}'::jsonb,
    disclaimer TEXT NOT NULL,
    source_urls JSONB NOT NULL DEFAULT '[]'::jsonb,
    report_meta JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE report_articles (
    report_id UUID NOT NULL REFERENCES reports(id) ON DELETE CASCADE,
    article_id UUID NOT NULL REFERENCES articles(id) ON DELETE CASCADE,
    rank_order INT NOT NULL,
    PRIMARY KEY (report_id, article_id)
);
```

The HTTP surface should be narrow and durable:

| Endpoint | Method | Purpose | Success codes | Failure codes |
|---|---|---|---|---|
| `/api/v1/analyze` | POST | Create a job and enqueue analysis | `202 Accepted`, optionally `200 OK` in sync-dev mode | `400`, `401`, `429`, `500` |
| `/api/v1/jobs/{job_id}` | GET | Poll job state and retrieve result link | `200 OK` | `404`, `500` |
| `/api/v1/reports/{report_id}` | GET | Fetch completed report JSON | `200 OK` | `404`, `500` |
| `/api/v1/reports` | GET | List recent reports, optionally by topic | `200 OK` | `400`, `500` |
| `/api/v1/health` | GET | Health/readiness | `200 OK` | `503` |

Paste-ready request/response contract:

```json
POST /api/v1/analyze
{
  "topic": "Tesla",
  "time_window": "7d",
  "country": "us",
  "language": "en",
  "sources": ["tavily", "gnews"],
  "max_articles": 10,
  "async": true
}
```

```json
202 Accepted
{
  "job_id": "4f8c0f53-0f6d-4a43-81de-cf6a4b4a7b79",
  "status": "queued",
  "status_url": "/api/v1/jobs/4f8c0f53-0f6d-4a43-81de-cf6a4b4a7b79"
}
```

```json
GET /api/v1/jobs/{job_id}
{
  "job_id": "4f8c0f53-0f6d-4a43-81de-cf6a4b4a7b79",
  "status": "succeeded",
  "report_id": "6a7cd5fb-c704-4d25-9265-a9e46d16d8be",
  "warnings": ["newsapi unavailable, continued with tavily and gnews"],
  "report_url": "/api/v1/reports/6a7cd5fb-c704-4d25-9265-a9e46d16d8be"
}
```

```json
GET /api/v1/reports/{report_id}
{
  "topic": "Tesla",
  "tldr": "Tesla faces a mixed setup driven by pricing pressure and autonomous-technology optimism...",
  "sentiment": "mixed",
  "bull_case": [
    "Autonomy and energy businesses remain upside drivers."
  ],
  "bear_case": [
    "Ongoing price cuts can pressure margins."
  ],
  "risks": [
    "margin compression",
    "regulatory scrutiny"
  ],
  "scenario_outlook": {
    "short_term": "Volatile around competitive pricing and regulatory developments.",
    "medium_term": "Depends on delivery growth and margin stability.",
    "long_term": "Improves if software and energy businesses scale meaningfully."
  },
  "source_comparison": {
    "common_themes": ["competition", "autonomy", "margins"],
    "conflicting_views": ["AI upside emphasis vs margin-risk emphasis"],
    "consensus": "mixed",
    "caveats": ["coverage skews heavily toward recent pricing actions"]
  },
  "disclaimer": "For informational market analysis only. Not financial advice and not a recommendation to buy or sell.",
  "source_urls": [
    "https://...",
    "https://..."
  ]
}
```

FastAPI adapter:

```python
# backend/app/api/v1/analyze.py
from fastapi import APIRouter, HTTPException, status
from backend.app.schemas.analyze import AnalyzeRequest, AnalyzeAccepted
from backend.app.services.report_store import create_job
from backend.app.tasks.analyze_topic import analyze_topic_task

router = APIRouter()

@router.post("/analyze", response_model=AnalyzeAccepted, status_code=status.HTTP_202_ACCEPTED)
async def analyze_topic(payload: AnalyzeRequest):
    if not payload.topic.strip():
        raise HTTPException(status_code=400, detail="topic must not be empty")

    job = create_job(payload)
    analyze_topic_task.delay(str(job.id))
    return AnalyzeAccepted(
        job_id=str(job.id),
        status="queued",
        status_url=f"/api/v1/jobs/{job.id}",
    )
```

The async execution choice should be **Celery + Redis for production-like MVP, FastAPI `BackgroundTasks` only for local dev**. FastAPI’s own docs explicitly say BackgroundTasks are good for small same-process work, and they recommend bigger tools like Celery for heavier workloads that can run in other processes or servers. Celery documents brokers and backends separately, supports Redis as both broker and backend, and supports automatic retries with exponential backoff via `autoretry_for` and `retry_backoff`. citeturn18view1turn17view0turn30view0turn17view2turn17view3

```python
# backend/app/core/celery_app.py
from celery import Celery
from backend.app.core.config import settings

celery_app = Celery(
    "market_intelligence",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    task_track_started=True,
    worker_prefetch_multiplier=1,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
)
```

```python
# backend/app/tasks/analyze_topic.py
from backend.app.core.celery_app import celery_app
from backend.app.graph.workflow import build_graph
from backend.app.services.report_store import load_job_input, mark_job_running, mark_job_succeeded, mark_job_failed

@celery_app.task(
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_jitter=True,
    max_retries=5,
)
def analyze_topic_task(self, job_id: str):
    mark_job_running(job_id)
    try:
        graph = build_graph()
        state = load_job_input(job_id)
        result = graph.invoke(state)
        mark_job_succeeded(job_id, result)
        return {"job_id": job_id, "status": "succeeded"}
    except Exception as exc:
        mark_job_failed(job_id, str(exc))
        raise
```

## Quality, deployment, observability, security, and sprint plan

The test strategy should be opinionated. Unit tests should cover canonical URL cleanup, duplicate clustering, provider payload normalization, prompt rendering, schema parsing, and final report fallback logic without any network access. Integration tests should run against Postgres and Redis in Docker, mock provider APIs with recorded fixtures, and verify the full `POST /analyze -> queue -> graph -> persisted report` path. A useful pattern is to keep **golden article fixtures** under `tests/fixtures/providers/` and **golden LLM outputs** under `tests/fixtures/llm/`, then write graph tests that validate only the shape and critical semantics of the resulting report, not every string literal.

A good developer test matrix is this:

| Layer | What to test | Example acceptance rule |
|---|---|---|
| Unit | `dedup.py`, URL canonicalization, ranking, prompt rendering | Duplicate syndicated URLs collapse into one cluster; Reuters vs FT separate when titles differ materially |
| Unit | Provider clients | Given official-like JSON payloads, normalization yields valid `ArticleCandidate` instances |
| Unit | LLM schema calls | Mocked OpenAI adapter returns valid `ArticleExtraction` and `FinalReport` objects |
| Integration | API + DB | `POST /analyze` creates a queued job row and returns polling URL |
| Integration | Worker + graph | Mock providers + mocked LLM produce persisted report and article rows |
| Integration | Partial failure | If GNews fails but Tavily succeeds, job ends `partial` or `succeeded` with warning rather than hard failure |
| Contract | JSON response | `/reports/{id}` always validates against response schema |

Deployment should be two containers plus two infrastructure services. One container runs the FastAPI app, one runs the Celery worker, and local/dev orchestration uses Postgres + Redis. The only secret-bearing runtime configuration should be environment variables or a secret manager, never committed files.

```dockerfile
# backend/Dockerfile.api
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app
COPY backend/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY backend/app /app/app
COPY backend/tests /app/tests

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

```dockerfile
# backend/Dockerfile.worker
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app
COPY backend/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY backend/app /app/app

CMD ["celery", "-A", "app.core.celery_app.celery_app", "worker", "--loglevel=INFO"]
```

```yaml
# infra/docker-compose.yml
services:
  api:
    build:
      context: ..
      dockerfile: backend/Dockerfile.api
    env_file:
      - ../.env
    ports:
      - "8000:8000"
    depends_on:
      - postgres
      - redis

  worker:
    build:
      context: ..
      dockerfile: backend/Dockerfile.worker
    env_file:
      - ../.env
    depends_on:
      - postgres
      - redis

  postgres:
    image: postgres:16
    environment:
      POSTGRES_DB: market_intel
      POSTGRES_USER: market_user
      POSTGRES_PASSWORD: market_pass
    ports:
      - "5432:5432"

  redis:
    image: redis:7
    ports:
      - "6379:6379"
```

```env
# .env.example
APP_ENV=development
LOG_LEVEL=INFO

DATABASE_URL=postgresql+psycopg://market_user:market_pass@postgres:5432/market_intel
REDIS_URL=redis://redis:6379/0

OPENAI_API_KEY=replace_me
OPENAI_MODEL=gpt-4.1

TAVILY_API_KEY=replace_me
GNEWS_API_KEY=replace_me
NEWSAPI_API_KEY=optional_dev_only

DEFAULT_SOURCES=["tavily","gnews"]
DEFAULT_LANGUAGE=en
DEFAULT_COUNTRY=us
DEFAULT_MAX_ARTICLES=10
FULLTEXT_TOP_N=5
FETCH_TIMEOUT_SECONDS=8
HTTP_CLIENT_TIMEOUT_SECONDS=15
```

For observability, use **structured logs + traces + metrics**. OpenTelemetry has official Python support for metrics, traces, and logs, although the Python docs currently classify logs as development status while traces and metrics are stable. The OpenTelemetry FastAPI instrumentation package supports automatic FastAPI request instrumentation. Prometheus client libraries expose metrics over an HTTP endpoint, which is enough for an MVP without adding a full APM vendor. citeturn16view4turn16view3turn16view5

Paste-ready metrics without third-party wrappers:

```python
# backend/app/core/metrics.py
from prometheus_client import Counter, Histogram

ANALYZE_REQUESTS = Counter(
    "market_analyze_requests_total",
    "Total analyze requests",
    ["status"]
)

ANALYZE_JOB_DURATION = Histogram(
    "market_analyze_job_duration_seconds",
    "Duration of analysis jobs"
)

PROVIDER_CALLS = Counter(
    "market_provider_calls_total",
    "Provider API calls",
    ["provider", "status_code"]
)

LLM_CALLS = Counter(
    "market_llm_calls_total",
    "LLM calls",
    ["schema", "status"]
)
```

```python
# backend/app/api/v1/health.py
from fastapi import APIRouter, Response
from prometheus_client import generate_latest, CONTENT_TYPE_LATEST

router = APIRouter()

@router.get("/health")
async def health():
    return {"status": "ok"}

@router.get("/metrics")
async def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
```

Recommended MVP SLOs should be written as product targets, not promises:
- `POST /api/v1/analyze` enqueue latency: **p95 < 500 ms**
- completed-job success rate excluding invalid user input: **>= 95%**
- job completion time for 10 deduped articles with 5 full-text fetches: **p95 < 120 seconds**
- schema-valid report generation on successful jobs: **100%**
- provider-failure graceful degradation: **single-provider outage should not cause total outage**

On security and legal posture, the instruction to Codex should be strict. First, because this app is about market topics, every report must include the no-financial-advice disclaimer. Second, provider restrictions matter materially: GNews free is for development/testing and non-commercial use; NewsAPI Developer is for development/testing only and not for staging or production; NewsAPI does not provide full content and GNews free truncates content. Third, direct full-text fetches from publisher URLs can be technically possible, but they should be **feature-flagged**, **rate-limited**, **domain-allowlisted when possible**, and run through SSRF protections such as private-IP blocking, connect/read timeouts, maximum response size, and content-type checks. Tavily documents its own rate limits and error handling, GNews documents both daily quota and requests-per-second limits, and OpenAI documents organization/project rate limits by model. citeturn4view5turn10view0turn4view4turn10view1turn2view1turn8view5turn16view0

A practical rate-limit and retry policy is:
- Tavily: respect `retry-after` on `429`; treat `advanced` search as a consciously budgeted path.
- GNews free: hard-cap calls to **1 request/second** and stay well below 100/day in dev.
- OpenAI: cap concurrent synthesis calls and use jittered retries for transient `429/5xx`.
- Queue payloads: send only IDs, never large article bodies, because Redis brokers are best for small messages. citeturn2view1turn8view5turn16view0turn30view0

The two-week sprint should be concrete enough for Codex to execute without clarification:

| Sprint slice | Deliverables | Acceptance criteria |
|---|---|---|
| Days one to two | Repo scaffold, settings, logging, Docker, Postgres, Redis | App boots locally; `/health` responds; migrations apply |
| Days three to four | Provider clients for Tavily and GNews, normalized `ArticleCandidate` schema | Topic query returns normalized candidates from both providers with fixture-backed tests |
| Days five to six | Dedup + ranking + selective fetch policy + Tavily Extract integration | Duplicate syndicated entries collapse correctly; top N fetch selection deterministic |
| Days seven to eight | OpenAI structured extraction service + Pydantic schemas + per-article extraction node | Mocked article texts produce valid `ArticleExtraction`; no free-form JSON parsing |
| Days nine to ten | Source comparison + final report synthesis + persistence | Completed job persists report, source comparison, and article signals |
| Days eleven to twelve | Celery worker + `/analyze` + `/jobs/{id}` + `/reports/{id}` | Async job lifecycle works end to end in Docker Compose |
| Days thirteen to fourteen | Metrics, error handling, docs, README, final test pass | Metrics exposed; partial-failure behavior works; README explains local run, env vars, and provider caveats |

The final acceptance criteria for the sprint should be: a developer can run `docker compose up`, submit `POST /api/v1/analyze` with a topic, poll the job endpoint, retrieve a persisted multi-source report, inspect raw article/provider payloads in Postgres, see metrics on `/metrics`, and verify that every successful report contains a disclaimer, source URLs, bull case, bear case, risks, and scenario outlook. That is the right bar for an MVP that is rigorous enough to hand to Codex and credible enough to demo to engineering interviewers.