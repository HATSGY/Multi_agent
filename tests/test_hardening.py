import io

import pandas as pd
import pytest

from app.adapter import guess, read_file
from app.analysis import DataError
from app.graph import build
from evaluation.run import anomaly_scores


def run(raw, **extra):
    return build().invoke({"question": "Why did sales change?", "raw": raw,
                           "mapping": guess(raw.columns), "dayfirst": False, **extra})


def months(values, **columns):
    dates = pd.date_range("2026-01-31", periods=len(values), freq="ME").strftime("%Y-%m-%d")
    return pd.DataFrame({"date": dates, "revenue": values, "units": 1, **columns})


def test_names_merge_across_case_and_spaces():
    out = run(months([100, 60], region=["North", " north "], product=["K", "k"]))
    assert [r["region"] for r in out["analytics"]["regions"]] == ["North"]
    assert out["facts"]["REG1"]["raw"] == -40


def test_rules_advice_passes_when_sales_rise():
    out = run(months([500, 1000], region="N", product="K"))
    assert out["approved"], out["feedback"]


def test_no_region_or_product_column():
    out = run(months([1000, 500]))
    assert out["approved"], out["feedback"]
    assert [r.action for r in out["recommendations"]] == ["Investigate the overall fall in revenue"]


def test_sheets_join_and_skips_are_reported():
    book = io.BytesIO()
    with pd.ExcelWriter(book) as writer:
        months([100]).to_excel(writer, sheet_name="a", index=False)
        later = months([1, 80]).iloc[1:].rename(columns={"revenue": " Revenue "})
        later.to_excel(writer, sheet_name="b", index=False)
        pd.DataFrame({"note": ["x"]}).to_excel(writer, sheet_name="info", index=False)
    book.name = "t.xlsx"
    book.seek(0)
    out = run(read_file(book))
    assert out["facts"]["REV_CUR"]["raw"] == 80
    assert any("'info'" in note for note in out["notes"])


def test_nearly_complete_month_needs_confirmation():
    raw = pd.DataFrame({"date": pd.date_range("2026-01-01", "2026-03-30").strftime("%Y-%m-%d"),
                        "revenue": 100})
    assert run(raw)["facts"]["REV_CUR"]["label"] == "Revenue 2026-02"
    confirmed = run(raw, last_month_complete=True)
    assert confirmed["facts"]["REV_CUR"]["label"] == "Revenue 2026-03"


def test_no_percentage_from_a_negative_base():
    assert "REV_PCT" not in run(months([-500, 100]))["facts"]


def test_question_about_a_named_month():
    raw = months([100, 900, 300, 500, 500], region="N", product="K")
    out = build().invoke({"question": "Why did sales fall in March?", "raw": raw,
                          "mapping": guess(raw.columns), "dayfirst": False})
    assert out["facts"]["REV_CUR"]["label"] == "Revenue 2026-03"
    assert out["facts"]["REV_CHANGE"]["raw"] == -600
    with pytest.raises(DataError, match="Cannot analyse"):
        build().invoke({"question": "Why did sales fall in January?", "raw": raw,
                        "mapping": guess(raw.columns), "dayfirst": False})


def test_month_length_is_flagged():
    raw = pd.DataFrame({"date": pd.date_range("2026-01-01", "2026-02-28").strftime("%Y-%m-%d"),
                        "revenue": 100})
    out = run(raw)
    assert out["facts"]["REV_DAY_PCT"]["raw"] == 0
    assert any("month length" in note for note in out["notes"])


def test_rise_gets_a_useful_recommendation():
    out = run(months([500, 1000], region="N", product="K"))
    assert out["approved"], out["feedback"]
    assert out["strategy"].recommendations[0].action == "Build on the sales gain in N"
    assert out["recommendations"][0].priority == "high"


def test_one_letter_region_names_pass_review():
    out = run(months([1000, 500], region="A", product="B"))
    assert out["approved"], out["feedback"]


def test_moderate_drop_detection_does_not_regress():
    scores = anomaly_scores(range(60))
    assert scores["recall_by_effect"]["-15%"] >= 0.3
    assert scores["precision"] >= 0.89
