"""Structured detail for each approved recommendation. All of it is computed, none by an LLM."""
import re
from typing import Literal

from app.llm import Recommendation
from app.schemas import Analytics, Fact, RecommendationDetail, Source

Level = Literal["high", "medium", "low"]
LEVELS: tuple[Level, ...] = ("low", "medium", "high")
CHANGE = re.compile(r"REV_CHANGE|VOLUME|MIX|PRICE|OTHER|(REG|PROD|ANOM)(_UP)?\d+")
RISKS = (
    (r"pric|discount|promot", "A price or promotion change can cut margin or only move demand "
                              "earlier; try it on a small scale first."),
    (r"stock|inventory|suppl|availab|deliver", "Adding stock before demand is confirmed ties up "
                                               "cash and can leave unsold goods."),
)


def detail(rec: Recommendation, action: str, facts: dict[str, Fact], analytics: Analytics,
           sources: list[Source], quality_score: int | None) -> RecommendationDetail:
    cited = [(k, facts[k]) for k in rec.evidence if k in facts]
    changes = [(k, f) for k, f in cited if CHANGE.fullmatch(k)]
    main = max((f for _, f in changes), key=lambda f: abs(f["raw"]), default=None)
    monthly = analytics["monthly"]
    base = monthly[-2]["revenue"] if len(monthly) > 1 else 0
    share = abs(main["raw"]) / base * 100 if main is not None and base > 0 else None

    priority: Level = "low"
    if share is not None and share >= 1:
        priority = "high" if share >= 5 else "medium"
    if share is None or main is None:
        impact = "Not sized: the evidence does not include a change in revenue."
    else:
        impact = (f"{main['label']}: {main['value']}, equal to {share:.1f}% of the "
                  "previous month's revenue.")

    # confidence is about the observed change, never about what the action will achieve
    anomaly = any(k.startswith("ANOM") for k, _ in cited)
    level = 2 if anomaly and len(changes) > 1 else 1 if changes else 0
    basis = ["an unusual value and a measured change" if level == 2
             else "a measured change" if level else "no measured change"]
    if quality_score is not None and quality_score < 70:
        level = max(0, level - 1)
        basis.append(f"lowered for data quality {quality_score}/100")

    month = monthly[-1]["month"] if monthly else "the latest month"
    subject = (main["name"] if main else "") or "all sales"
    risks = [text for pattern, text in RISKS if re.search(pattern, action, re.I)]
    return RecommendationDetail(
        problem=f"{cited[0][1]['label']}: {cited[0][1]['value']}" if cited else "Not stated",
        action=action,
        evidence=[f"{k}: {f['label']} = {f['value']}" for k, f in cited],
        impact=impact,
        priority=priority,
        confidence=LEVELS[level],
        confidence_basis="Based on " + "; ".join(basis) + ". The cause is not established.",
        expected_outcome="Not estimated: this data cannot show what the action would change.",
        risks=["Acting before the cause is confirmed may waste effort."] + risks,
        verification=(f"After the next complete month, compare revenue for {subject} with {month} "
                      "and note what else changed."),
        sources=[s.url for s in sources if s.fact_id in rec.evidence])
