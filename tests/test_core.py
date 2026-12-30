import pandas as pd
import pytest

from app.analysis import OPTIONAL, REQUIRED, DataError, prepare
from app.graph import build
from app.llm import Recommendation, Strategy
from app.review_checks import check

MAP = {c: c for c in REQUIRED + OPTIONAL}


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)


def run():
    df, notes = prepare(pd.read_csv("data/sample.csv"), MAP)
    return build().invoke({"question": "Why?", "df": df, "notes": notes})


def test_planted_problem_found():
    r = run()
    f = r["facts"]
    assert f["REV_CHANGE"]["raw"] == -72000
    assert "South" in f["REG1"]["label"] and "Kettle" in f["PROD1"]["label"]
    assert sum(f[k]["raw"] for k in ("VOLUME", "MIX", "PRICE", "OTHER")) == pytest.approx(-72000)
    assert r["approved"]


def test_invented_numbers_rejected():
    s = Strategy(recommendations=[Recommendation(action="Cut 20%", reason="x", evidence=["A"])])
    assert check(s, {"A": {}})


def test_missing_column():
    with pytest.raises(DataError):
        prepare(pd.DataFrame({"date": []}), MAP)


def test_retry_limit_withholds(monkeypatch):
    bad = Strategy(recommendations=[Recommendation(action="Cut 9", reason="x", evidence=[])])
    monkeypatch.setattr("app.agents.strategist.rule_strategy", lambda f: bad)
    r = run()
    assert r["attempts"] == 3 and not r["approved"] and "NOT APPROVED" in r["report"]


def test_digits_in_product_names_allowed():
    s = Strategy(recommendations=[Recommendation(action="Review SKU 12", reason="{A}",
                                                 evidence=["A"])])
    assert not check(s, {"A": {"name": "SKU 12"}})


def test_currency_and_day_first_dates():
    raw = pd.DataFrame({"date": ["31/05/2026", "2026-06-30"], "region": ["N", "N"],
                        "product": ["K", "K"], "units": [1, 1],
                        "revenue": ["₹1,200", "Rs. 900"]})
    df, _ = prepare(raw, {c: c for c in raw.columns}, dayfirst=True)
    assert df.revenue.tolist() == [1200, 900]
    assert df.date.dt.month.tolist() == [5, 6]


def test_pipeline_finds_planted_problems():
    from evaluate import main
    assert main(5)["pipeline"]["correct"] == "15/15"
