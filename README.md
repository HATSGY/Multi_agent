# Multi-Agent Ops Crew (core)

    pip install -r requirements.txt
    python make_sample.py
    python -m pytest
    streamlit run dashboard.py

Without GEMINI_API_KEY and GEMINI_MODEL (set as environment variables; `.env` is not
auto-loaded) a rule-based strategist is used. Docker: `docker run --env-file .env`.

Flow: analyst -> strategist -> reviewer (up to 3 attempts) -> writer.
The LLM never types numbers: it cites fact IDs that code fills in.
The reviewer checks numbers and IDs only, not the quality of reasoning.

Set APP_PASSWORD to require a shared password; serve behind HTTPS.
Evaluate: `python evaluate.py 10` (measures figures and worst segments only,
not recommendation quality).

Not built: research agent, LLM reviewer, manager routing, FastAPI, database,
per-user accounts, spending caps, cost estimate, PDF export.
