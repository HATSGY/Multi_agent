from app import llm_reviewer
from app.llm import Recommendation, Strategy

STATE = {"facts": {"A": {"value": "-5"}}, "attempts": 1, "strategy": Strategy(
    recommendations=[Recommendation(action="Check", reason="{A}", evidence=["A"])])}


def test_problem_requests_one_rewrite(monkeypatch):
    monkeypatch.setattr(llm_reviewer, "ask", lambda f, r, q: (["Unsupported cause"], 10))
    assert not llm_reviewer.llm_review(STATE)["approved"]
    second = llm_reviewer.llm_review({**STATE, "attempts": 2})
    assert not second["approved"] and second["final"] and "Unsupported cause" in second["review"]


def test_failed_review_is_not_claimed(monkeypatch):
    def fail(facts, recs, question):
        raise RuntimeError("quota")

    monkeypatch.setattr(llm_reviewer, "ask", fail)
    assert "unavailable" in llm_reviewer.llm_review(STATE)["review"]