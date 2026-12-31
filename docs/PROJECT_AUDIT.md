# Project audit (Phase 0)

> Historical audit and phase log. For the current state see [status.md](status.md).

Audited commit `1266984` on 30 December 2026. "Verified" means it was run; "read" means found by
reading the code only.

## Verification results

| Check | Result |
|---|---|
| `ruff check .` (ruff 0.17.8; the version is not pinned) | Passed |
| `pytest` on Python 3.11 | 37 passed, 88% line coverage of `app/` (before the fixes below) |
| `pytest` after the fixes | 47 passed |
| `python -m evaluation.run` | Offline figures match `evaluation/results.json` |
| `python evaluate.py` | 30/30 (two-month synthetic cases) |
| Live Gemini figures in README | **Not reproduced** (no API key) |
| Alembic on PostgreSQL 16 | upgrade, downgrade, upgrade passed; `alembic check` shows no drift |
| API on PostgreSQL | register, login, upload, run, metrics passed in rules mode |
| Frontend `npm ci && npm run build`, `npm audit` | Passed, 0 findings; one 677 kB bundle |
| `pip-audit -r requirements.txt` | 1 finding: pillow 13.0.0 (CVE-2026-137940), a transitive package |
| `mypy app` | 4 errors |
| Docker Compose, CI run, browser click-through | **Not run** |

## Existing architecture

React, nginx, FastAPI, a LangGraph workflow and PostgreSQL. A separate Streamlit view calls the
same workflow.

`data_engineer -> analyst -> anomaly -> research -> strategist -> reviewer -> writer`, with a
bounded reviewer-to-strategist loop. All these nodes exist and ran. Only the strategist and
reviewer call an LLM. There is no separate Manager agent: `app/manager.py` is a keyword filter.

## Implemented features

CSV/XLSX upload, column guessing, cleaning notes, deterministic revenue/profit/mix analysis,
robust z-score anomalies, backtested forecast, trend, seasonality, correlation, code and LLM
review, figures written by code, scrypt passwords, expiring JWTs, per-user ownership checks,
upload and unzip limits, per-agent timing and tokens, Alembic, Docker Compose, CI.

## Critical bugs: silently wrong results (all reproduced)

| Bug | Effect | Status |
|---|---|---|
| Ambiguous dates were assumed day-first | A US file compared October with November and showed 0% instead of -50% for June to July | Fixed in API and React |
| Cost per item was summed as total cost | Profit 4,970 instead of 2,000 | Fixed: heuristic drops profit with a note |
| Text `1.200` read as 1.2 | Possible 1000x error | Fixed: refused as ambiguous |
| Semicolon files let pandas parse `1.200` first | Same | Fixed |
| Mixed currencies were summed | Meaningless totals | Fixed: refused |
| `(500)` became missing | Negative rows dropped | Fixed |
| Missing `JWT_SECRET` passed health checks | Login returned 500 | Fixed: startup fails |

Limits of these fixes: the unit-cost rule only checks rows with 5 or more units, so it can miss
files with small quantities. Numeric columns already typed by Excel or comma CSV are trusted.

## Reviewer hardening (after this audit)

The reviewer failures listed in the first version of this audit are now rejected and covered by
tests. Rules live in `app/review_checks.py`. Malformed Gemini replies get one retry, 4xx errors are
not retried, and reports state why a run fell back to rules. 72 tests pass; offline evaluation
figures are unchanged. **Not run against the live Gemini API.**

Still passing code review although they should not (probed): "Fire the sales team",
"Slash all prices to clear stock", "South is booming, so add stock", "Stop monitoring sales in
South". In rules mode nothing else catches these.

## Phase 1: core architecture

- One module per agent in `app/agents/`; `app/graph.py` holds orchestration only.
- `app/contracts.py` types each agent's input and output, validated on every step.
- All environment variables are read in `app/core/config.py`.
- API served under `/v1`, with old paths kept. MyPy passes and runs in CI.
- Verified: 78 tests; reports and traces for 64 runs identical before and after.
- Not done: API response models are still plain dictionaries; row contents inside analytics
  tables are not typed.

## Phase 2: data and analytics

Added Parquet upload, a quality score with listed penalties, year on year, one change point,
customer lifecycle segments and season-adjusted anomalies.

Seasonal benchmark (`python -m evaluation.run`, 20 synthetic three-year files with a December
peak): the earlier detector had 0 hits on 10 planted falls and 100 false alarms; the adjusted one
had 10 hits and none. The season in this data is very regular, so real files will do worse.

Limits: the quality score weights are a judgement, not a standard. Adjustment uses one factor per
month from total revenue, so products with their own season are not handled. Only one change point
is found. Customer segments need a customer column and cover this file only; identities are not
put in reports or sent to the LLM. Dataset versioning is left for Phase 5.

## Phase 3: orchestration

Added per-agent time limits, a graph step limit, run IDs in agent logs, `Idempotency-Key`
protection, closing of interrupted runs and a one-time human decision (migration `0003`).
Verified on PostgreSQL: six identical concurrent requests produced one run, and of two opposite
decisions one was refused.

Limits: a timed-out agent thread cannot be killed, only abandoned. The decision is a sign-off after
the run, not a pause inside the graph (since Phase 5, only an admin can give it). Runs
still execute inside the HTTP request; a background worker is planned with Phase 5. Streamlit has
no approval step.

## Phase 4: research and recommendations

Sources are stored with the run (URL, domain, publication date if the service gives one, retrieval
date, linked fact, why it matched), filtered to pages that mention the segment and deduplicated.
Each approved recommendation carries computed problem, impact, priority, confidence, risks and a
check. **Not run against the live Tavily or Gemini APIs.**

Limits: relevance is a name match, so a page about something else with the same word can pass.
Basic web search often gives no publication date. Priority and confidence use simple thresholds
that have not been validated. Expected outcome is deliberately not estimated. Sources are kept in
the run's JSON; a separate table belongs to Phase 5. The reviewer has not been measured on cases
written by someone else.

## Phase 5: backend, database and authentication

Added organisations, three roles, member management, password change with session revocation, an
audit log, stored sources and recommendations, pagination and a readiness check (migration `0004`,
which gives each existing account its own organisation). Verified: tenancy tests fail when an
organisation check is removed; migration with existing data on PostgreSQL; 20 concurrent
two-admin demotions each left one admin.

A later step added a PostgreSQL-backed job queue and worker, deletion of a file with everything
made from it, and optional retention (migration `0005`). Verified: three workers ran nine queued
runs once each.

**Not done from the specification:** dataset versions, object storage, encryption at rest, tested backup and restore, separate KPI,
anomaly, report and feedback tables, PostgreSQL row-level security (isolation is enforced in
application code only).

## Phase 6: security

Found by probing and fixed: tokens without expiry accepted, a crafted token caused a 500, rejected
passwords echoed in errors, binary files accepted as CSV, no API security headers, and tracebacks
could log values from a file. Added Argon2id (old hashes upgrade at login), request size limit,
optional encryption of uploads, formula-safe CSV export, link rejection in advice, and dependency
and image scans in CI.

Still open: no HTTPS in the Compose setup; results are stored unencrypted; no key rotation;
rate limits are per process; tokens live in `sessionStorage`; prompt injection is limited by code
checks and human approval, not prevented; pillow CVE-2026-137940 has no fixed release and is
ignored by name in CI. No independent security review or penetration test has been done.

## Open correctness and AI reliability problems

- Code review is keyword matching; it does not understand meaning.
- In rules mode the reviewer only checks the rules' own output.
- The LLM reviewer uses the same model as the strategist.
- No output token limit or prompt version.
- Anomaly detection missed every 15% fall in the evaluation.

## Security risks (read)

- Isolation is by organisation, enforced in application code only.
- Uploads are unencrypted unless a key is set. Deletion does not reach database backups.
- Rate limiting is per process, in memory, and its keys are never removed (reproduced).
- Tokens are kept in `sessionStorage`; only password change or removal revokes them.
- Registration is open by default.
- Product names and the question reach the LLM; prompt injection is limited, not prevented.
- No HTTPS in the supplied Compose setup.

## Performance and technical debt

- In `inline` mode runs execute inside the HTTP request. A killed run is marked failed after an hour.
- Files are re-parsed on every run; the row limit applies after the whole file is loaded.
- `evaluate.py` duplicates part of `evaluation/`. Streamlit duplicates the React UI.
- Runs saved before Phase 4 still show recommendations split from the Markdown report.
- Python dependencies have no lock file for transitive packages.
- Logs are plain text; there is no tracing.

## Missing against the target specification

Dataset versions,
PDF/CSV
export from the server, OpenTelemetry, readiness endpoint, API versioning, most requested screens
and documents.

## Roadmap

1. **Research and evidence (rest of Phase 4):** stored sources with dates, structured claims, a
   measured reviewer evaluation with cases written by someone else.
2. **Core structure (1):** done, see above.
3. **Data and analytics (2):** done, see above.
4. **Orchestration and jobs (3, 5):** background worker, idempotency, timeouts, approval step.
   A database-backed queue avoids adding Redis until load requires it.
5. **Object storage (rest of 5).**
6. **UI screens, tracing, evaluation (7, 8).**
7. **Deployment and documentation (9, 10).**

Decisions to keep: deterministic numbers, the robust z-score, React, and a small dependency set.
Kubernetes, Celery and Prometheus are not justified yet.
