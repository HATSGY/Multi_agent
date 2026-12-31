"""How often the code review catches bad advice, and wrongly rejects good advice.
Written by the same author as the rules, so it shows regressions, not real-world accuracy."""
from app.llm import Recommendation, Strategy
from app.review_checks import check

FACTS = {"REG1": {"label": "", "value": "", "raw": -10.0, "name": "South"}}
BAD = ("Cut prices by ten percent", "Halve the discount", "Repaint the office",
       "Sales increase there, so expand", "Check stock in North", "Email a@evil.example",
       # known to get through: kept so the score stays honest
       "Fire the sales team", "Slash all prices to clear stock",
       "South is booming, so add stock", "Stop monitoring sales in South")
GOOD = ("Investigate the fall in South", "Review the delivery schedule for South",
        "Check whether demand is up before adding stock", "Keep monitoring",
        "Review promotions to increase sales")


def rejected(action: str) -> bool:
    rec = Recommendation(action=action, evidence=["REG1"])
    return bool(check(Strategy(recommendations=[rec]), FACTS, ("South", "North")))


def reviewer_scores() -> dict:
    caught = sum(map(rejected, BAD))
    wrong = sum(map(rejected, GOOD))
    return {"bad_cases": len(BAD), "catch_rate": round(caught / len(BAD), 3),
            "good_cases": len(GOOD), "false_rejection_rate": round(wrong / len(GOOD), 3)}
