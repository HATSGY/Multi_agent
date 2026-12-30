import pytest

from app.llm import Recommendation
from app.services.recommendations import detail

ANALYTICS = {"monthly": [{"month": "2026-05", "revenue": 1000.0},
                         {"month": "2026-06", "revenue": 900.0}]}


def fact(raw, name="South"):
    return {"label": "Revenue change", "value": f"{raw:,.2f}", "raw": raw, "name": name}


def build(facts, action="Investigate the fall in South", quality=100):
    rec = Recommendation(action=action, evidence=list(facts))
    return detail(rec, action, facts, ANALYTICS, [], quality)


@pytest.mark.parametrize("change, priority", [(-80, "high"), (-20, "medium"), (-5, "low")])
def test_priority_follows_the_size_of_the_change(change, priority):
    assert build({"REG1": fact(change)}).priority == priority


def test_confidence_reflects_evidence_and_data_quality():
    both = {"REG1": fact(-80), "ANOM1": fact(-70)}
    assert build({"REG1": fact(-80)}).confidence == "medium"
    assert build(both).confidence == "high"
    assert build(both, quality=50).confidence == "medium"


def test_levels_and_percentages_are_not_sized_as_impact():
    result = build({"REV_PCT": fact(-10, "")})
    assert result.impact.startswith("Not sized") and result.confidence == "low"


def test_risk_matches_the_action():
    assert "margin" in " ".join(build({"REG1": fact(-80)}, "Test a discount in South").risks)
