import pandas as pd
import pytest

from app import research
from app.adapter import guess
from app.graph import build

FACTS = {"PROD1": {"name": "Kettle"}, "REG1": {"name": "South"}}


def reply(**extra):
    return {"title": "Kettle demand", "url": "https://example.com/a", "content": "", **extra}


@pytest.fixture
def service(monkeypatch):
    """Stands in for the network call only."""
    monkeypatch.setenv("TAVILY_API_KEY", "x")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    queries = []

    def answer(results):
        def search(query):
            queries.append(query)
            return results
        monkeypatch.setattr(research, "search", search)
        return queries
    return answer


def test_no_key_is_reported(monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    assert research.find_sources(FACTS) == ([], "Not performed: no search key configured.")


def test_unsafe_and_irrelevant_results_are_dropped(service):
    service([reply(title="Kettle [news]"), reply(url="javascript:alert(1)"),
             reply(url="https://user@evil.example/a"),
             reply(title="Unrelated", url="https://example.com/b")])
    sources, note = research.find_sources({"PROD1": {"name": "Kettle"}})
    assert [s.url for s in sources] == ["https://example.com/a"] and note == ""
    assert sources[0].title == "Kettle news" and sources[0].fact_id == "PROD1"
    assert sources[0].retrieved and sources[0].published is None


def test_duplicates_are_removed_across_findings(service):
    queries = service([reply(content="South"),
                       reply(url="https://www.example.com/a/?utm_source=x", content="South")])
    sources, _ = research.find_sources(FACTS)
    assert len(queries) == 2 and len(sources) == 1


@pytest.mark.parametrize("value, expected", [
    ("2026-03-05T10:00:00Z", "2026-03-05"), ("Thu, 05 Mar 2026 10:00:00 GMT", "2026-03-05"),
    ("last week", None), (None, None)])
def test_publication_date_is_never_guessed(value, expected):
    assert research.published(value) == expected


def test_service_failure_is_not_hidden(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "x")

    def fail(query):
        raise OSError
    monkeypatch.setattr(research, "search", fail)
    assert "failed" in research.find_sources(FACTS)[1]


def run():
    raw = pd.read_csv("data/sample.csv")
    return build().invoke({"question": "Why?", "raw": raw, "mapping": guess(raw.columns)})


def test_recommendations_are_complete_and_linked(service, monkeypatch):
    service([])
    first = run()["recommendations"]
    names = [first[0].evidence[0].split("'")[1]] if "'" in first[0].evidence[0] else []
    assert first and names
    service([reply(title=f"{names[0]} outlook", url="https://example.com/x")])
    out = run()
    detail = out["recommendations"][0]
    assert detail.sources == ["https://example.com/x"]
    assert detail.priority in {"high", "medium", "low"} and detail.risks
    assert detail.expected_outcome.startswith("Not estimated")
    assert "Business impact:" in out["report"] and "retrieved" in out["report"]


def test_queries_carry_no_figures(service):
    queries = service([])
    run()
    assert queries and not any(ch.isdigit() for q in queries for ch in q)


def test_withheld_advice_has_no_details(monkeypatch):
    from app.llm import Recommendation, Strategy
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr("app.agents.strategist.rule_strategy", lambda facts: Strategy(
        recommendations=[Recommendation(action="Repaint the office", evidence=["REG1"])]))
    out = run()
    assert not out["approved"] and out["recommendations"] == []
