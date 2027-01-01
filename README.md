# Multi-Agent Business Intelligence Operations Crew

![ci](https://github.com/HATSGY/Multi_agent/actions/workflows/ci.yml/badge.svg)

**Problem:** sales moved, and someone has to work out where and by how much before deciding
what to check. Upload sales data and get measured changes, anomalies, a forecast and reviewed
suggestions on what to investigate. Python does every calculation; the LLM only words advice.

![Dashboard, rule-based mode](docs/dashboard.png)

## Features

- CSV, Excel and Parquet upload with column mapping, cleaning notes and a data-quality score
- Year-on-year comparison, lasting-shift detection and customer segments (new, returning, lapsed)
- Revenue, profit, volume, mix and price breakdown; regional and product views
- Anomaly detection, adjusted for season once a file has 25 months of history
- One-month forecast with backtest, trend, seasonality and price-volume correlation
- Months with no data are reported as gaps, not counted as zero sales
- Reviewed recommendations with evidence IDs; figures are written by code
- React dashboard, REST API, run history and per-agent time and token tracking

## Architecture

```mermaid
flowchart LR
    UI[React] --> API[FastAPI] --> O[LangGraph workflow]
    API --> DB[(PostgreSQL)]
    O -.-> G[Gemini]
    O -.-> T[Tavily, optional]
```

```mermaid
flowchart LR
    D[Data Engineer] --> A[Business Analyst] --> N[Anomaly] --> R[Research]
    R --> S[Strategist] --> V[Reviewer]
    V -- up to 2 rewrites --> S
    V --> W[Report]
```

Only the Strategist and Reviewer use an LLM. Anomaly and Research failures do not stop a run.
Code review rejects typed numbers, claims that contradict the cited figures, unproven causes,
regions or products named without evidence, actions unrelated to sales data, and opposite
price, stock, promotion or discount actions on the same segments. It matches
words, so it cannot judge whether plausible advice is sensible.
If Gemini cannot write advice, rules do, and the report says why. If its review is unavailable, advice is withheld.

**Stack:** Python 3.11, LangGraph, pandas, Pydantic, FastAPI, SQLAlchemy, Alembic,
PostgreSQL, React, TypeScript, Recharts, Docker Compose, GitHub Actions.

## Quick start (Docker)

```bash
cp .env.example .env    # set POSTGRES_PASSWORD (letters and digits) and JWT_SECRET
docker compose up -d --build --wait
```

Registration is closed by default, so create the first admin:

```bash
docker compose exec api python -m app.create_admin <username>
```

Open http://localhost:8080 (change with `WEB_PORT`), sign in and upload `data/sample.csv`.
Gemini needs `GEMINI_API_KEY` and `GEMINI_MODEL`.

## Development

```bash
python -m pip install -r requirements-dev.txt
python -m alembic upgrade head          # needs DATABASE_URL and JWT_SECRET
python -m app.create_admin <username>
python -m uvicorn app.api.main:app --reload
cd frontend && npm ci && npm run dev    # second terminal, Node.js 22+
python -m pytest && python -m ruff check . && python -m mypy
```

## API

Interactive documentation is at `/docs` on the API (port 8000 in development).

Each agent has a time limit (`AGENT_TIMEOUT_SECONDS`, default 240). Send an `Idempotency-Key`
header with a run request to make retries safe. Approved recommendations stay *pending* until the
organisation's admin approves or rejects them with `POST /v1/runs/{id}/decision`.

Each approved recommendation states its problem, evidence, impact, priority, confidence, risks and
how to check it, all computed by code. With `TAVILY_API_KEY` set, sources are listed with dates and
the finding they relate to; the product or region name is sent to Tavily, never sales figures.

### Organisations and roles

Each organisation starts with one admin, made with `create_admin` or, if
`ALLOW_REGISTRATION=true`, by signing up. Admins add members; there are no email
invites. Viewers read reports, analysts also upload and run, admins also approve, manage members
and read the audit log (`GET /v1/audit`). Lists take `limit` (up to 100) and `offset`, and return
`X-Total-Count`. `GET /v1/ready` checks that the database is migrated.

**Back up the database before upgrading**, then run `alembic upgrade head`. With Docker
Compose:

```
docker compose up -d db
docker compose exec db pg_dump -U postgres -Fc -f /tmp/backup.dump bi
docker compose cp db:/tmp/backup.dump ./backup.dump
```

### Background worker and data deletion

With `RUN_MODE=worker` a run request returns `202` with status `queued`, and `python -m app.worker`
executes it; poll `GET /v1/runs/{id}`. Docker Compose does this. The default, `inline`, does the
work inside the request and needs no worker. Start more workers for more runs at once.

Admins delete a file, and every report made from it, with `DELETE /v1/datasets/{id}`. Set
`DATA_RETENTION_DAYS` to delete old uploads automatically (0, the default, keeps them). Audit log
entries are kept. `python scripts/smoke.py http://127.0.0.1:8080/api/v1` checks a running setup.

### Paths

Paths are served under `/v1` on the API (`/api/v1` through the web proxy). The old unversioned
paths still work.

| Method and path (after `/v1`) | Purpose |
|---|---|
| POST `/auth/register`, `/auth/login`, `/auth/logout` | Account and session; register is off by default |
| POST `/datasets` | Upload a file |
| POST `/datasets/{id}/runs` | Run the agents |
| GET `/runs`, `/runs/{id}` | History and results |
| GET `/runs/{id}/recommendations.csv` | Export advice, with spreadsheet formulas neutralised |
| POST `/runs/{id}/decision` | Admin approves or rejects |
| DELETE `/datasets/{id}` | Delete a file and its reports |
| GET `/metrics`, `/health` | Performance and health |

## Example output

On the sample file: revenue 840,000 to 768,000 (-8.6%), all of it from South / Kettle, which
is flagged as a high-severity anomaly (48,000 against a typical 120,000).

## Evaluation

```bash
python -m evaluation.run            # offline, free
python -m evaluation.run --live 3   # adds 3 cases against Gemini
```

Offline results on generated data (from `evaluation/results.json`; 60 cases for the workflow):

| Measure | Result |
|---|---|
| Revenue change correct (Python and workflow share this code) | 100% |
| Planted region and product ranked top (falls of 30% or more) | 87.5% |
| Anomaly precision / recall | 100% / 81.2% |
| Anomaly recall for falls of 15% / 30% / 60% | 33% / 92% / 100% |

Limits: the data is synthetic with one event per file, so real files will be harder. The
offline workflow uses rule-based recommendations. Code checks match words and cannot
judge advice; `python -m evaluation.run` reports how many sample cases they catch. Recommendation quality needs human rating and is
not measured. A few live cases are too few to rank the approaches.

Live check, 3 cases (too few for general conclusions): a single LLM call ranked the right
driver 3/3 times but gave the exact revenue change 0/3 times (about 3,900 tokens, 3.7 s).
The workflow got both 3/3, with totals computed in Python (about 1,800 tokens, 8.9 s).

## Security

- Argon2id passwords, expiring and revocable tokens, organisation isolation, size-limited and
  content-checked uploads, rate limits and CI scans.
- The browser signs in with an HttpOnly cookie. Keep `COOKIE_SECURE=true` except for plain HTTP
  on your own machine. API clients can send a Bearer token.
- Five wrong passwords lock that username for up to 15 minutes.
- Your question, summary figures and region and product names are sent to Gemini.
- With `DATA_ENCRYPTION_KEY` set, uploads and reports are encrypted in the database, and
  `python -m app.encrypt_existing` encrypts older rows. Questions and decision comments are not.
  Keep the key apart from backups: without it the encrypted data cannot be read.
- **Serve it over HTTPS** before anyone other than you can reach it.

## Deployment

Compose listens on your own computer only. For HTTPS, upgrades, backup and rollback see
[docs/deployment.md](docs/deployment.md).

## Limitations

- Compares the last two complete months; the first month is not checked for completeness.
- Up to three falling and one rising region and product are listed. Recommendations suggest what to check, not proven causes.
- The forecast and shift detection use only the unbroken months since the last gap, and the
  forecast needs at least six.
- No Isolation Forest, server-made PDF or live timeline.
- Research links are matched by name and are unverified.
- Prompt injection is limited (structured output, no tools, code checks, human approval).

What is finished, partial and missing: [docs/status.md](docs/status.md).

## License

MIT, see [LICENSE](LICENSE).
