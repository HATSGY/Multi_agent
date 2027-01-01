"""Agent 5: Gemini words the advice; rules do when it cannot."""
import logging
import re

from app.contracts import StrategistInput, StrategistOutput
from app.core import config
from app.llm import Recommendation, Strategy, gemini_strategy

log = logging.getLogger("ops")


def rule_strategy(facts: dict) -> Strategy:
    recs = []
    for key, f in facts.items():
        if re.fullmatch(r"(REG|PROD)1", key) and f["name"] != "Unknown":
            recs.append(Recommendation(
                action=f"Investigate the fall in sales for {f['name']}",
                reason=f"Revenue there changed by {{{key}}}. Check stock, pricing and promotions "
                       "as possible causes (hypotheses).",
                evidence=[key]))
    if not recs and facts["REV_CHANGE"]["raw"] < 0:
        recs.append(Recommendation(
            action="Investigate the overall fall in revenue", evidence=["REV_CHANGE"],
            reason="Total revenue change: {REV_CHANGE}. Check orders, pricing and stock "
                   "as possible causes (hypotheses)."))
    if facts["REV_CHANGE"]["raw"] > 0:
        gains = [(k, f) for k, f in facts.items()
                 if re.fullmatch(r"(REG|PROD)_UP1", k) and f["name"] != "Unknown"]
        for key, f in gains:
            recs.append(Recommendation(
                action=f"Build on the sales gain in {f['name']}", evidence=[key],
                reason=f"Revenue there changed by {{{key}}}. Check stock cover, and whether "
                       "pricing or promotions may have helped (hypotheses)."))
        if not gains:
            recs.append(Recommendation(
                action="Find which orders lifted revenue", evidence=["REV_CHANGE"],
                reason="Total revenue change: {REV_CHANGE}. Check whether it is likely to "
                       "repeat before adding stock."))
    if not recs:
        recs.append(Recommendation(action="Keep monitoring", evidence=["REV_CHANGE"],
                                   reason="Total revenue change: {REV_CHANGE}."))
    return Strategy(recommendations=recs)


def strategist(inp: StrategistInput) -> StrategistOutput:
    attempts = inp.attempts + 1
    fallback = ""
    if config.llm():
        try:
            result, used = gemini_strategy(inp.question, inp.facts, inp.feedback)
            return StrategistOutput(strategy=result, attempts=attempts, mode="Gemini",
                                    tokens=inp.tokens + used)
        except Exception as e:  # any API or parsing failure falls back to rules
            fallback = type(e).__name__
            log.warning("Gemini failed: %s", fallback)
    return StrategistOutput(strategy=rule_strategy(inp.facts), attempts=attempts,
                            mode="rules", fallback=fallback, tokens=inp.tokens)
