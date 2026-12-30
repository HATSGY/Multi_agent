# Ops Crew: why did sales change?

![ci](https://github.com/HATSGY/Multi_agent/actions/workflows/ci.yml/badge.svg)

Upload retail sales data and get a report on what changed between the last two complete
months, with recommendations to investigate. Python does the calculations. Gemini writes
the recommendations.

**Status:** six agents in one LangGraph workflow. It is not production ready.

## Analytics

- **Forecast:** one month ahead. Last value, 3-month average, linear trend and (with 24+ months) same month last year are compared by rolling-origin backtest (MAE, RMSE, MAPE).
- **Trend:** slope of the last 12 months. **Seasonality:** needs 24 months.
- **Correlation:** price changes against unit changes per product, at least 8 changes.

## How it works

```mermaid
flowchart LR
    D[Data Engineer] --> A[Business Analyst] --> N[Anomaly] --> R[Research]
    R --> S[Strategist] --> V[Reviewer]
    V -- rewrite --> S
    V --> W[Report]
```

Only the Strategist and Reviewer use Gemini. Research uses Tavily when configured.
The Reviewer fails closed: unresolved or unavailable reviews withhold recommendations.

- **Numbers:** each computed value has an ID. The strategist cites IDs and code fills in
  the values. Typed digits and unknown IDs are rejected.
- **Failures:** if Gemini is unavailable, a rule-based strategist is used. The report
  states which source was used.
- **Privacy:** raw rows are not sent by the dashboard. Your question, summary figures and
  product and region names are sent to Gemini. The evaluation baseline sends its
  synthetic rows.

## Quick start

Requires Python 3.11 or newer.

```bash
python -m pip install -r requirements.txt
python make_sample.py
python -m streamlit run dashboard.py
```

Upload `data/sample.csv`. It contains a planted fall in Kettle sales in the South region.

## Configuration

Optional. Create a `.env` file (never commit it):

```
GEMINI_API_KEY=
GEMINI_MODEL=
APP_PASSWORD=
```

Without a key and model, the app uses the rule-based strategist. `APP_PASSWORD` adds a
shared password to the dashboard.

## Input data

Required columns (you map your own names in the app): `date`, `region`, `product`,
`units`, `revenue`. `cost` is optional and enables profit figures.

## Testing and evaluation

```bash
python -m pip install ruff
python -m ruff check .
python -m pytest
python evaluate.py 3     # uses Gemini quota if configured
```

One early run on 3 small synthetic cases:

| | Pipeline | Single LLM call |
|---|---|---|
| Correct answers | 9/9 | 9/9 |
| Time (seconds) | 208 | 66 |
| Tokens | 8,167 | 6,671 |

Both were equally accurate, and the single call was faster and used fewer tokens. This
is not a like-for-like comparison: the pipeline also writes recommendations. At least one
Gemini call failed during the run, and recommendation quality was not scored.

Measured before the LLM reviewer was added.

## Limitations

- Code checks numbers and IDs, and a second Gemini call reviews the wording; it can still miss errors.
- Only the last two complete months are compared.
- A keyword router chooses which results to show based on the question.
- Research returns unverified links only. No API, database, user accounts or PDF export.
- Free-tier Gemini quotas can be exhausted quickly.
- The Docker image has not been verified.

## Roadmap

1. Evidence extraction for research sources
2. Verified Docker deployment and hosted demo

## REST API

Set `DATABASE_URL` and `JWT_SECRET` in `.env` (see `.env.example`), then:

```bash
python -m alembic upgrade head
python -m uvicorn app.api.main:app --reload
```

Interactive docs: http://127.0.0.1:8000/docs. For local development only: registration is
open, the login limit is per process, and runs execute inside the request.

## React dashboard

Needs Node.js 22+. With the API running, in a second terminal:

```bash
cd frontend
npm ci
npm run dev
```

Open http://localhost:5173. The dev server forwards `/api` to the API on port 8000.

## Observability

Each run stores every agent step: status, time, tokens, what it contributed and, for the
Reviewer, why a draft was rejected. `GET /metrics` totals them per user. Cost is an estimate
from one blended price, `LLM_COST_PER_MILLION_TOKENS`; input and output are not separated.
