# Ops Crew: why did sales change?

![ci](https://github.com/HATSGY/Multi_agent/actions/workflows/ci.yml/badge.svg)

Upload retail sales data and get a report on what changed between the last two complete
months, with recommendations to investigate. Python does the calculations. Gemini writes
the recommendations.

**Status:** working core of a planned six-agent system. It is not production ready.

## How it works

```mermaid
flowchart LR
    U[CSV or Excel] --> P[Validate and map columns]
    P --> A[Analyst: Python KPIs]
    A --> S[Strategist: Gemini or rules]
    S --> R[Reviewer: code checks]
    R -- failed, up to 3 attempts --> S
    R -- passed or limit reached --> W[Writer: report]
```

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

## Limitations

- The reviewer checks numbers and IDs, not reasoning. Recommendations can be badly worded
  or suggest causes the data cannot support.
- Only the last two complete months are compared.
- The question does not yet change which analysis runs.
- No research agent, LLM reviewer, manager agent, API, database, user accounts or PDF export.
- Free-tier Gemini quotas can be exhausted quickly.
- The Docker image has not been verified.

## Roadmap

1. Manager agent to route questions
2. LLM reviewer for unsupported claims
3. Research agent with cited sources
4. Verified Docker deployment and hosted demo
