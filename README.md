# Multi-Agent Business Intelligence Operations Crew

![ci](https://github.com/HATSGY/Multi_agent/actions/workflows/ci.yml/badge.svg)

**Problem:** sales moved, and someone has to work out where and by how much before deciding
what to check. Upload sales data and get measured changes, anomalies, a forecast and reviewed
suggestions on what to investigate. Python does every calculation; the LLM only words advice.

![Dashboard, rule-based mode](docs/dashboard.png)

## Features

- CSV, Excel and Parquet upload with column mapping, cleaning notes and a data-quality score
- Year-on-year comparison, lasting-shift detection and customer segments (new, returning, lapsed)
- Anomaly detection adjusts for season once a file has 25 months of history
- Revenue, profit, volume, mix and price breakdown; regional and product views
- Anomaly detection, one-month forecast with backtest, trend, seasonality and correlation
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
    V -- rewrite once --> S
    V --> W[Report]
```

Only the Strategist and Reviewer use an LLM. Anomaly and Research failures do not stop a run.
Code review rejects typed numbers, claims that contradict the cited figures, unproven causes,
regions or products named without evidence, and actions unrelated to sales data. It matches
words, so it cannot judge whether plausible advice is sensible.
If Gemini cannot write advice, rules do, and the report says why. If its review is unavailable, advice is withheld.

**Stack:** Python 3.11, LangGraph, pandas, Pydantic, FastAPI, SQLAlchemy, Alembic,
PostgreSQL, React, TypeScript, Recharts, Docker Compose, GitHub Actions.

## Quick start (Docker)

```bash
cp .env.example .env    # set POSTGRES_PASSWORD (letters and digits) and JWT_SECRET
docker compose up -d --build --wait
```

Open http://localhost:8080 (change with `WEB_PORT`), create an account and upload
`data/sample.csv`. Gemini needs `GEMINI_API_KEY` and `GEMINI_MODEL`.

## Development

```bash
python -m pip install -r requirements-dev.txt
python -m alembic upgrade head          # needs DATABASE_URL and JWT_SECRET
python -m uvicorn app.api.main:app --reload
cd frontend && npm ci && npm run dev    # second terminal, Node.js 22+
python -m pytest && python -m ruff check . && python -m mypy
```

The image now starts the API by default; the earlier Streamlit view still runs: `python -m streamlit run dashboard.py`.

## API

Interactive documentation is at `/docs` on the API (port 8000 in development).

Each agent has a time limit (`AGENT_TIMEOUT_SECONDS`, default 240). Send an `Idempotency-Key`
header with a run request to make retries safe. Approved recommendations stay *pending* until the
organisation's admin approves or rejects them with `POST /v1/runs/{id}/decision`.
After pulling this change run `alembic upgrade head` (Docker Compose does it on start).

Each approved recommendation states its problem, evidence, impact, priority, confidence, risks and
how to check it, all computed by code. With `TAVILY_API_KEY` set, sources are listed with dates and
the finding they relate to; the product or region name is sent to Tavily, never sales figures.

### Organisations and roles

Each sign-up creates an organisation and is its admin. Admins add members; there are no email
invites. Viewers read reports, analysts also upload and run, admins also approve, manage members
and read the audit log (`GET /v1/audit`). Lists take `limit` (up to 100) and `offset`, and return
`X-Total-Count`. `GET /v1/ready` checks that the database is migrated.

**Back up the database before upgrading** (migration `0004` changes existing tables). With Docker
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

### Security notes

Passwords use Argon2id. Set `DATA_ENCRYPTION_KEY` to encrypt uploaded files in the database; keep
the key separately from backups, because losing it loses the files. Reports and results are not
encrypted. `GET /v1/runs/{id}/recommendations.csv` exports advice with spreadsheet formulas
neutralised. **Serve it over HTTPS** (a reverse proxy in front of the web container) before anyone
other than you can reach it.

Paths are served under `/v1` on the API (`/api/v1` through the web proxy). The old unversioned
paths still work.

| Method and path (after `/v1`) | Purpose |
|---|---|
| POST `/auth/register`, `/auth/login` | Account and token |
| POST `/datasets` | Upload a file |
| POST `/datasets/{id}/runs` | Run the agents |
| GET `/runs`, `/runs/{id}` | History and results |
| GET `/metrics`, `/health` | Performance and health |

## Example output

On the sample file: revenue 840,000 to 768,000 (-8.6%), all of it from South / Kettle, which
is flagged as a high-severity anomaly (48,000 against a typical 120,000).

## Evaluation

```bash
python -m evaluation.run            # offline, free
python -m evaluation.run --live 3   # adds 3 cases against Gemini
```

Offline results on 60 generated datasets (8 to 18 months, 1 to 10% noise):

| Measure | Result |
|---|---|
| Revenue change correct (Python and workflow share this code) | 100% |
| Planted region and product ranked top (falls of 30% or more) | 87.5% |
| Anomaly precision / recall | 89.5% / 70.8% |
| Anomaly recall for falls of 15% / 30% / 60% | 0% / 83% / 100% |

Limits: the data is synthetic with one event per file, so real files will be harder. The
offline workflow uses rule-based recommendations. Evidence checks confirm that cited IDs
exist, not that they support the advice. Recommendation quality needs human rating and is
not measured. A few live cases are too few to rank the approaches.

Live check, 3 cases (too few for general conclusions): a single LLM call ranked the right
driver 3/3 times but gave the exact revenue change 0/3 times (about 3,900 tokens, 3.7 s).
The workflow got both 3/3, with totals computed in Python (about 1,800 tokens, 8.9 s).

## Security

Passwords are hashed with scrypt, tokens expire after an hour, users see only their own data,
uploads are size-limited and calls are rate-limited. Names from files are stripped of link and
HTML characters. Your question, summary figures and region and product names are sent to
Gemini. Uploaded files are stored unencrypted.

## Deployment

Compose listens on your own computer only. Before going public: add HTTPS in front of `web`,
set `ALLOW_REGISTRATION=false` after creating your accounts, keep secrets in the host's secret
store, back up the database and use a shared rate limiter for more than one API process.

## Limitations

- Compares the last two complete months; the first month is not checked for completeness.
- Drivers are listed only for falls. Recommendations suggest what to check, not proven causes.
- Isolation Forest, a server-made PDF and live timeline are not built.
- Research links are unverified. Runs execute inside the web request.
- Prompt injection is limited (structured output, no tools, code checks), not eliminated.

## License

MIT, see [LICENSE](LICENSE).

## First admin, sign-in and encryption

Registration is closed by default. Create the first admin with
`python -m app.create_admin <username>` (in Docker:
`docker compose exec api python -m app.create_admin <username>`).

The browser signs in with an HttpOnly cookie. `COOKIE_SECURE` is `true` unless set to `false`,
which is only for plain HTTP on your own machine. API clients can still send a Bearer token.
Five wrong passwords lock that username for up to 15 minutes.

Before upgrading, back up the database, then run `alembic upgrade head`. With
`DATA_ENCRYPTION_KEY` set, new uploads and reports are encrypted; `python -m app.encrypt_existing`
encrypts older rows. Keep the key safe: without it that data cannot be read, and older code
cannot read encrypted rows. Questions and decision comments are not encrypted.
