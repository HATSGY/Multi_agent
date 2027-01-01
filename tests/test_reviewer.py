import pandas as pd
import pytest

from app import llm
from app.adapter import guess
from app.graph import build
from app.llm import Recommendation, Strategy
from app.review_checks import check

FACTS = {"REG1": {"raw": -10, "name": "South"}, "PROD1": {"raw": -8, "name": "Kettle"},
         "REV_CHANGE": {"raw": -10, "name": ""}, "ANOM1": {"raw": 5, "name": "North / Mixer"}}


def review(action, evidence="REG1"):
    rec = Recommendation(action=action, evidence=[evidence])
    return check(Strategy(recommendations=[rec]), FACTS, ("South", "North", "Kettle", "Mixer"))


@pytest.mark.parametrize("action, evidence", [
    ("Cut prices by ten percent", "REG1"), ("Halve the discount", "REG1"),
    ("Double the promotion budget", "REG1"), ("Raise stock by 5%", "REG1"),
    ("Sales increase there, so expand promotions", "REG1"),
    ("Demand is rising, so add stock", "REG1"), ("Repaint the office", "REG1"),
    ("Check stock levels in North", "REG1"), ("Check South pricing", "REV_CHANGE"),
    ("Find out why revenue dropped for Mixer", "ANOM1"), ("Cut prices by a quarter", "REG1"),
    ("The fall is a result of bad pricing", "REG1")])
def test_bad_advice_is_rejected(action, evidence):
    assert review(action, evidence)


@pytest.mark.parametrize("action, evidence", [
    ("Investigate the fall in South", "REG1"), ("Double-check stock records in South", "REG1"),
    ("Check whether demand is up before adding stock", "REG1"),
    ("Review promotions to increase sales", "REG1"), ("Keep monitoring", "REV_CHANGE"),
    ("Compare Kettle pricing with competitors", "PROD1"),
    ("Audit two-wheeler stock in South", "REG1"),
    ("Confirm the Mixer spike in North against invoices", "ANOM1")])
def test_reasonable_advice_passes(action, evidence):
    assert review(action, evidence) == []


def sample_run():
    raw = pd.read_csv("data/sample.csv")
    return build().invoke({"question": "Why?", "raw": raw, "mapping": guess(raw.columns)})


@pytest.fixture
def gemini(monkeypatch):
    """Stand in for the network call only; the workflow itself is real."""
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setenv("GEMINI_MODEL", "test")
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)

    def answer(*replies):
        queue = list(replies)

        def call(prompt, schema, tries=3):
            return (queue.pop(0) if len(queue) > 1 else queue[0]), 1
        monkeypatch.setattr(llm, "call_gemini", call)
    return answer


def test_workflow_withholds_bad_advice(gemini):
    gemini('{"recommendations":[{"action":"Repaint the office","evidence":["REG1"]}]}')
    out = sample_run()
    assert not out["approved"] and out["attempts"] == 3
    assert "NOT APPROVED" in out["report"] and "Repaint" not in out["report"]


def test_malformed_reply_is_retried(gemini):
    gemini("not json", '{"recommendations":[]}')
    strategy, tokens = llm.gemini_strategy("Why?", {}, [])
    assert strategy.recommendations == [] and tokens == 2


def test_fallback_reason_is_reported(gemini):
    gemini("not json")
    out = sample_run()
    assert out["mode"] == "rules" and "Gemini failed: ValidationError" in out["report"]


@pytest.mark.parametrize("code, calls", [(400, 1), (503, 2)])
def test_only_transient_errors_are_retried(monkeypatch, code, calls):
    from google import genai
    seen = []

    class Failure(Exception):
        def __init__(self):
            self.code = code

    class Client:
        def __init__(self, **kwargs):
            self.models = self

        def generate_content(self, **kwargs):
            seen.append(1)
            raise Failure

    monkeypatch.setattr(genai, "Client", Client)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    monkeypatch.setenv("GEMINI_MODEL", "test")
    with pytest.raises(Failure):
        llm.call_gemini("x", llm.Suggestions, tries=2)
    assert len(seen) == calls


def pair(first, second, evidence=("REG1", "REG1")):
    recs = [Recommendation(action=a, evidence=[e]) for a, e in zip((first, second), evidence)]
    errors = check(Strategy(recommendations=recs), FACTS, ("South", "North", "Kettle", "Mixer"))
    return [e for e in errors if "contradicts" in e]


def test_opposite_moves_on_one_segment_are_rejected():
    assert pair("Raise prices in South", "Cut prices in South")
    assert pair("Add stock in South", "Reduce inventory in South")


def test_compatible_moves_pass():
    assert not pair("Raise prices in South", "Add stock in South")
    assert not pair("Add stock in South", "Increase stock in South")
    assert not pair("Add stock in South", "Reduce stock of Kettle", ("REG1", "PROD1"))
