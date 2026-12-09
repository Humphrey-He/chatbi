# Cross-border ChatBI local demo

This is a small, runnable demonstration built from synthetic data. The supplied project materials describe an architecture and interview claims, but do not include executable ChatBI code or reproducible evidence for the résumé metrics. This repository measures only the checks described in `data/golden_questions.json` and never reports the historical 68%→90%+ or day→second claims as demo results.

## Plan and scope

The demo implements a FastAPI question endpoint, LangGraph flow, explainable local Schema/metric/Few-shot retrieval, sqlglot AST validation, EXPLAIN before execution, a bounded repair loop, dimension attribution, and a small parser golden set. Elasticsearch, Milvus, and BGE-M3 remain optional extension points. With no LLM configured, deterministic templates keep the flow runnable.

Model-generated SQL is opt-in for local deployments through `LLM_ENABLED=true` and the `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`, and optional `LLM_FALLBACK_MODEL` environment variables. The public portfolio Compose deployment pins `LLM_ENABLED=false`, so an exported host variable cannot enable upstream calls. The API key is read only by the server. When enabled locally, Chat Completions tries the primary model first, then the backup after a provider or response failure. If both fail, the query uses the deterministic SQL candidate. Every generated statement still passes the existing read-only SQL AST checks and `EXPLAIN` preflight before execution. Offline evaluation keeps the LLM disabled.

## Storage and safety boundary

SQLite is the default and creates only the small local `data/chatbi_demo.sqlite3` file. PostgreSQL is supported through a secure connection to a **dedicated, empty ChatBI demo database** that you control. Never point this demo at production or another application's database.

Use a dedicated empty `chatbi_demo` database and least-privilege account. The app never creates PostgreSQL tables automatically. Synthetic rows are inserted only when `ALLOW_SYNTHETIC_SEED=true`, the configured database already has an `orders` table, and that table is empty. The seeder refuses non-empty tables. The DB URL must use SQLite or PostgreSQL via psycopg. PostgreSQL statements have a 5-second statement timeout.

If your approved PostgreSQL server is reachable only through a private network, connect through your organization's approved VPN or SSH tunnel. Keep tunnel hostnames, private addresses, usernames, and keys in your own environment. Do not commit them to this repository.

Create the dedicated empty `chatbi_demo` database and least-privilege account there, then set an environment URL such as:

```powershell
$env:DATABASE_URL = 'postgresql+psycopg://chatbi_demo:<password>@127.0.0.1:15432/chatbi_demo'
$env:ALLOW_SYNTHETIC_SEED = 'true'
```

If no separately approved database is available, keep the default SQLite configuration. No remote PostgreSQL connection or write was performed while building this demo.

## Run locally

```powershell
cd <path-to-chatbi-project>
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e '.[dev]'
$env:ALLOW_SYNTHETIC_SEED = 'true'
uvicorn app.api:app --reload
```

Open `http://127.0.0.1:8000/docs`. Try `POST /ask` with `近7天各站点有效GMV`, then `GET /attribute?question=为什么近两周物流妥投异常增加&dimension=channel`. `/health` reports whether storage is ready. The default seeder creates 3,600 deterministic synthetic orders anchored at December 9, 2026. They span US/UK/DE/CA sites, Amazon/Shopify/eBay platforms, 16 SKUs, four logistics channels, late deliveries, cancellations, and refunds.

With PostgreSQL, provision the demo table from the SQLAlchemy model or an approved migration before starting. The local app does not apply DDL remotely. Seeding is opt-in and uses only generated data.

## Tests and evaluation

```powershell
pytest
python -m app.evaluate
```

The golden set compares query routing and ordered SQL result rows. Run `python -m app.evaluate` to get the current result for the 12 authored questions against the 3,600-row `synthetic-chatbi-2026-12-09-v2` fixture. LLM is disabled for evaluation and the seven-day window is fixed to December 2 inclusive through December 9 exclusive. A case passes only when metric, dimension, execution and rounded ordered result rows match. This small authored set cannot substantiate the résumé's 68%→90%+ claim. SQL AST, API and attribution checks run with `pytest`.

Run `python -m app.evaluate` after starting the API once with synthetic seeding enabled. It compares actual SQL result rows to the static golden rows in `data/golden_questions.json`. If the database has no seeded fixture, the evaluator reports `not_run` rather than an accuracy.

## Production boundary

This demo uses keyword scoring for its local retrieval baseline. It does not implement production BGE-M3 embeddings, Milvus or Elasticsearch connectors, authorization/tenant isolation, data masking, a mature cost-based plan gate, chart rendering, production-grade financial FX conversion, or a statistically meaningful accuracy benchmark. The configured LLM endpoint follows the OpenAI-compatible chat completions shape and is optional. Repair rounds are bounded at three; every attempt and reason is returned.

## Interview preparation

See [`docs/agent_interview_playbook.md`](docs/agent_interview_playbook.md) for an evidence-aware guide to Agent evaluation, tool execution, HITL controls, state recovery, business metrics, and the boundaries of this ChatBI demo.
