import pandas as pd
import pytest

from app import analysis
from app.adapter import adapt, guess
from app.analysis import DataError, clean, to_number
from app.llm import Recommendation, Strategy
from app.llm_reviewer import figures
from app.review_checks import check


def sales(**extra):
    data = {"date": ["2026-05-31", "2026-06-30"], "revenue": [100, 80], **extra}
    return pd.DataFrame(data)


def test_number_styles():
    assert to_number(pd.Series(["1.200,50", "900,00"])).tolist() == [1200.5, 900]
    assert to_number(pd.Series(["₹1,20,000", "Rs. 900.50"])).tolist() == [120000, 900.5]
    with pytest.raises(DataError):
        to_number(pd.Series(["1.200,50", "1,200.50"]))


def test_blank_cost_keeps_revenue():
    raw = sales(cost=[50, None])
    table, notes = adapt(raw, guess(raw.columns), True)
    assert table.revenue.sum() == 180 and "cost" not in table
    assert any("no cost" in n for n in notes)


def test_duplicates_reported_and_raw_limit(monkeypatch):
    raw = pd.concat([sales(), sales()])
    assert any("identical" in n for n in adapt(raw, guess(raw.columns), True)[1])
    monkeypatch.setattr("app.adapter.MAX_ROWS", 3)
    with pytest.raises(DataError):
        adapt(raw, guess(raw.columns), True)
    assert analysis.MAX_ROWS > 3


def test_false_claim_rejected():
    bad = Recommendation(action="Celebrate", evidence=["A"],
                         reason="Sales doubled because a competitor closed")
    errors = " ".join(check(Strategy(recommendations=[bad]), {"A": {"raw": -20}}))
    assert "says a rise" in errors and "unproven cause" in errors


def test_spelled_out_number_rejected():
    bad = Recommendation(action="Examine the mix", reason="It changed by fifty-four thousand",
                         evidence=["A"])
    assert check(Strategy(recommendations=[bad]), {"A": {"raw": 1}})


def test_figures_come_from_labels(monkeypatch):
    facts = {"VOLUME": {"label": "Effect of units sold", "value": "-126,000.00", "raw": -126000}}
    rec = Recommendation(action="Check unit sales", evidence=["VOLUME"])
    assert check(Strategy(recommendations=[rec]), facts) == []
    assert figures(rec, facts) == "Effect of units sold: -126,000.00"


def test_names_cannot_inject_markdown():
    assert clean("![x](https://evil.example/p.png) <b>") == "!x(https://evil.example/p.png) b"
