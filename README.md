# Text-to-SQL Data Agent

An **agentic AI data analyst**: ask a question in natural language (French or English) about a sales database, and the agent writes the SQL itself, executes it **read-only**, **corrects itself when a query fails**, and returns the answer as a table plus an automatically chosen chart.

Built with Python, FastAPI, Streamlit, Plotly and the Groq API (`qwen/qwen3.8-27b`). The LLM is behind a small provider abstraction (`app/llm.py`), so swapping Groq for another provider means writing one small class. The database is configurable through `DATABASE_URL` (`app/db.py`): **SQLite** for development and tests, **PostgreSQL 16** in production, where the agent connects as a dedicated **read-only role** (see *Database*).

---

## Screenshots

Live deployment: http://130.110.246.177:8000

![Revenue by city — generated SQL, result table and bar chart](docs/images/agent-desktop.png)

![Top 5 products — generated SQL, result table and pie chart](docs/images/agent-chart.png)

<img src="docs/images/agent-mobile.png" alt="Mobile view — best-selling product in Casablanca" width="320">

## The agentic loop

```
        ┌─────────────────────────────────────────────────────┐
        │                                                     │
        ▼                                                     │
  Question ──► LLM writes SQL ──► SQL guard validates ──► Read-only
        (schema-aware prompt,      (SELECT-only,            execution
         few-shot examples)         whitelisted tables)     (SQLite mode=ro /
                                                             PostgreSQL RO role)
                                        │                       │
                                        └───── error ───────────┘
                                   error fed back to the LLM,
                                   up to 3 attempts total
        │
        ▼
  Result table + automatic chart (line / bar / pie / none)
```

The full attempt history is returned with every answer — the self-correction is not a claim, it is in the API response and visible in the UI.

## Features

- **Schema-aware prompting** — the model receives a precise schema document (`app/schema_doc.py`) including business rules (e.g. *revenue = completed orders only*), plus few-shot examples.
- **Self-correction loop** — validation rejections and SQLite errors are sent back to the model with the faulty query; up to 3 attempts.
- **Safety by construction** — see the *Safety* section below.
- **Automatic charts** — chosen from the result shape: date + value → line, categories + value → bar (top 15) or pie (share over ≤ 6 categories), otherwise table only.
- **Two database backends** — SQLite locally, PostgreSQL 16 in production, selected by `DATABASE_URL`; the prompt, schema doc and executor all adapt to the dialect.
- **Measured quality** — a 25-question evaluation set with hand-written reference SQL, scored by execution accuracy (see *Evaluation*).

## Dataset

Synthetic but realistic Moroccan e-commerce data, generated deterministically (`scripts/generate_data.py`, fixed seed — re-running produces the identical database):

| Table | Rows |
|---|---|
| categories | 8 |
| products | 40 |
| customers | 300 |
| orders | 1,500 (year 2026) |
| order_items | 3,365 |

Moroccan cities (Casablanca, Rabat, Marrakech, Agadir, Tanger, Fès…), Moroccan products (huile d'argan, tajine, babouches, safran de Taliouine…), prices in MAD.

## Database

The backend is chosen by `DATABASE_URL` (`app/db.py`):

| Configuration | URL | Used for |
|---|---|---|
| SQLite (default) | *(unset)*, a plain path, or `sqlite:///data/sales.db` | local development, unit tests |
| PostgreSQL 16 | `postgresql://text2sql_ro@host:5432/text2sql` | production |

Both backends hold the **identical** dataset — the generator is dialect-aware and produces the same rows from the same seed on either engine (verified: identical row counts, and identical customer ids for the homonymous customers).

**PostgreSQL layout** (on the production VM): a dedicated database `text2sql` with two roles —

- `text2sql_owner` — owns the tables; used **only** by the data generator;
- `text2sql_ro` — `SELECT`-only grants on the five sales tables; this is the role the agent connects as. Writes are refused by the database itself (`InsufficientPrivilege`), before any application-level check.

Generate the PostgreSQL dataset (as the owner role; drops and recreates the five tables):

```bash
python scripts/generate_data.py \
    --database-url postgresql://text2sql_owner@127.0.0.1:5432/text2sql
```

Then point the agent at it:

```bash
export DATABASE_URL=postgresql://text2sql_ro@127.0.0.1:5432/text2sql
```

## Quickstart

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

cp .env.example .env        # then put your GROQ_API_KEY in .env

python scripts/generate_data.py     # builds data/sales.db
uvicorn app.api:app --port 8000     # API  -> http://127.0.0.1:8000/docs
streamlit run streamlit_app.py      # UI   -> http://127.0.0.1:8501
```

## API example

```bash
curl -X POST http://127.0.0.1:8000/api/ask \
  -H 'Content-Type: application/json' \
  -d '{"question": "Quel est le chiffre d’affaires par ville ?"}'
```

Response (abridged):

```json
{
  "question": "Quel est le chiffre d'affaires par ville ?",
  "success": true,
  "sql": "SELECT c.city, SUM(oi.quantity * oi.unit_price) AS revenue FROM orders o JOIN ... WHERE o.status = 'completed' GROUP BY c.city ORDER BY revenue DESC",
  "columns": ["city", "revenue"],
  "rows": [["Casablanca", 1203573.44], ["Rabat", 820669.37], "..."],
  "chart": {"type": "bar", "figure": { "... Plotly JSON ..." }},
  "attempts": 1,
  "history": [{"attempt": 1, "sql": "...", "error": null}],
  "error": null
}
```

## Evaluation

Method: 25 natural questions (`eval/questions.json`), each with a hand-written reference SQL. The agent's result set is compared to the reference result set (**execution accuracy**, the standard Text-to-SQL metric; floats rounded to 2 decimals; order-insensitive unless the reference has an `ORDER BY`). Full per-question detail in [`eval/results.md`](eval/results.md). Reproduce with `python eval/run_eval.py`, or against PostgreSQL with `python eval/run_eval.py --database-url postgresql://text2sql_ro@…` (the reference SQL always runs against the canonical SQLite dataset — both backends hold identical data).

**Real results** (run on 2026-12-05, `qwen/qwen3.8-27b` via Groq):

| Metric | PostgreSQL 16 (production) | SQLite (development) |
|---|---|---|
| Execution accuracy | **24/25 = 96.0 %** | **24/25 = 96.0 %** |
| Mean attempts per question | 1.00 | 1.00 |

History: the first measured run scored 19/25 = 76.0 %. A prompt-only pass (explicit ranking rule — always select the measure used in `ORDER BY` next to the label; a status-filter rule — plain order counts include every status; a `LEFT JOIN … IS NULL` anti-join example) fixed 4 of the 6 failures: **23/25 = 92.0 %**. A second prompt-only pass (group-by-id rule; fact-table anti-join rule) plus the PostgreSQL port then fixed the last two semantic failures, and the set was re-measured in full on both backends: **24/25 = 96.0 %** on each.

Honest failure analysis (verified by inspecting the generated SQL of the 1 remaining failure):

- **A tie at the LIMIT boundary (1 question, both backends)** — for "top 3 categories by quantity sold", the agent's SQL is semantically correct (same categories, same quantities). But two categories tie at 630 units (*Agroalimentaire* and *Sport & Plein air*), the reference and the agent break the tie in opposite orders, and the strict ordered comparison (the reference has an `ORDER BY`) counts it as a failure. It is an ordering artifact of tied rows, not a wrong answer — and it is left in the score, because the yardstick does not move.

The two failures of the 92 % run are gone: the agent now groups customers by `id` (the two *Yasmine Fassi*, ids 64 and 272, are no longer merged) and tests "never sold" directly against `order_items` membership.

## Safety

The agent can only *read*, enforced at three independent layers:

1. **SQL guard** (`app/sql_guard.py`) — single statement, `SELECT` only (CTEs allowed if they end in `SELECT`), a forbidden-keyword list (INSERT/UPDATE/DELETE/DROP/ALTER/CREATE/PRAGMA/…), and a table whitelist.
2. **Read-only connection** — SQLite opened with URI `mode=ro` plus `PRAGMA query_only = ON`; on PostgreSQL, the agent connects as the `text2sql_ro` role (SELECT-only grants — the database itself refuses writes) inside a session additionally switched to read-only.
3. **Execution timeout** — SQLite's progress handler locally; `statement_timeout` on PostgreSQL.

## Tests

46 automated tests, all passing, **none of them needs an API key or a live server** (the agent is tested against scripted fake LLMs):

```bash
pip install -r requirements-dev.txt
pytest -q
```

They cover: the SQL guard (valid SELECTs + every forbidden class), the chart chooser (each result shape), the agent loop (immediate success, self-correction after an execution error, self-correction after a guard rejection, graceful failure after 3 attempts), the API (health + ask, with a fake LLM), and the database configuration (URL parsing for both backends, precedence rules, the agent running against a `sqlite:///` URL). One additional opt-in test (`-m pgtest`, enabled by setting `TEXT2SQL_PG_TEST_URL`) verifies a live PostgreSQL through the read-only role — including that a `DELETE` is refused by the database itself; with it, the suite is 47 tests.

## Project structure

```
app/
  agent.py       the agentic loop (prompt -> guard -> execute -> retry)
  db.py          DATABASE_URL parsing + read-only execution (SQLite / PostgreSQL)
  llm.py         LLM provider abstraction (Groq implementation)
  sql_guard.py   SELECT-only validation, table whitelist
  schema_doc.py  schema documentation injected into the prompt (per dialect)
  charts.py      chart selection from the result shape
  api.py         FastAPI: GET /health, POST /api/ask
scripts/
  generate_data.py   seeded synthetic-data generator -> SQLite file or PostgreSQL
streamlit_app.py     chat UI (SQL, table, chart, attempt history)
eval/
  questions.json     25 questions + reference SQL
  run_eval.py        evaluation runner -> results.md
  results.md         the latest real evaluation report
tests/               pytest suite (fake LLMs, no network)
Dockerfile           API image (see note below)
```

## Docker

```bash
docker build -t text2sql-data-agent .
docker run -p 8000:8000 -e GROQ_API_KEY=... text2sql-data-agent
```

> Note: the Dockerfile follows the standard `python:3.12-slim` pattern and generates the database at image build time, but it has **not been built in the author's current sandbox (no Docker available there)** — it is provided as-is.

## Limits & future work

- Two SQL dialects (SQLite, PostgreSQL); MySQL would need its own prompt/doc variant. The guard itself is dialect-agnostic.
- One database, one schema — no multi-database routing.
- The evaluation set is small (25 questions) and single-domain; a larger set with paraphrases would measure robustness better. One of the 25 is decided by tie-breaking order at a `LIMIT` boundary (see failure analysis).
- The application itself is not deployed yet; the production *database* (PostgreSQL 16 on the Azure VM) is live and the agent connects to it via `DATABASE_URL`.
- Possible extensions: query-result caching, a second provider implementation behind `app/llm.py`, and deploying the API + UI on a small VPS.
