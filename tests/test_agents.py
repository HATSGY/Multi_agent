import pandas as pd

from app.adapter import guess
from app.agents.anomaly import find_anomalies
from app.graph import build


def run(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    raw = pd.read_csv("data/sample.csv")
    return build().invoke({"question": "Why?", "raw": raw, "mapping": guess(raw.columns)})


def test_all_agents_run_and_anomaly_found(monkeypatch):
    r = run(monkeypatch)
    assert [t["agent"] for t in r["trace"]] == [
        "data_engineer", "analyst", "anomaly", "research", "strategist", "reviewer", "writer"]
    assert [a.segment for a in r["anomalies"]] == ["South / Kettle"]
    assert r["approved"] and "## Anomalies" in r["report"]


def test_optional_agent_failure_is_isolated(monkeypatch):
    def broken(df):
        raise RuntimeError("boom")

    monkeypatch.setattr("app.agents.anomaly.find_anomalies", broken)
    r = run(monkeypatch)
    assert r["trace"][2]["status"] == "failed" and r["report"]


def test_short_history_has_no_anomalies():
    df = pd.DataFrame({"date": pd.to_datetime(["2026-05-31", "2026-06-30"]),
                       "region": "N", "product": "K", "revenue": [100, 1]})
    assert find_anomalies(df) == []
