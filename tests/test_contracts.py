import pandas as pd
import pytest
from pydantic import ValidationError

from app import contracts as c
from app.adapter import guess
from app.graph import AGENTS, build, run_agent


def state():
    raw = pd.read_csv("data/sample.csv")
    return {"question": "Why?", "raw": raw, "mapping": guess(raw.columns)}


def test_every_agent_has_a_contract():
    assert [name for name, *_ in AGENTS] == [
        "data_engineer", "analyst", "anomaly", "research", "strategist", "reviewer", "writer"]
    assert all(issubclass(contract, c.Contract) for _, _, contract, _ in AGENTS)


def test_bad_input_is_refused_and_traced():
    node = run_agent("analyst", lambda inp: None, c.AnalystInput)
    with pytest.raises(ValidationError) as failure:
        node({"question": "Why?", "df": "not a table"})
    assert failure.value.trace[-1]["status"] == "failed"


def test_bad_output_is_refused():
    with pytest.raises(ValidationError):
        c.ReviewerOutput(approved="perhaps", feedback=[], review="")
    with pytest.raises(ValidationError):
        c.ResearchOutput(research=[], surprise=1)


def test_streamed_updates_match_what_the_dashboard_reads(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    seen = state()
    for update in build().stream(dict(seen), stream_mode="updates"):
        for out in update.values():
            assert "status" not in out and out["trace"]
            seen.update(out)
    assert {"df", "report", "analytics", "mode", "attempts", "trace"} <= set(seen)


def test_unexpected_analytics_key_is_not_silently_dropped():
    analytics = {"monthly": [], "trend": "", "seasonality": "", "forecast": None,
                 "regions": [], "products": [], "correlations": [], "new_metric": 1}
    with pytest.raises(ValidationError):
        c.AnalystOutput(facts={}, focus="overall", analytics=analytics)
