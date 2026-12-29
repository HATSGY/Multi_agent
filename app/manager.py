"""Keyword router: picks which facts the question is about. Uses no API quota."""
import re

TOPICS = {
    "region": r"\b(regions?|areas?|zones?|where)\b",
    "product": r"\b(products?|items?|skus?)\b",
    "profit": r"\b(profits?|profitability|margins?|costs?)\b",
}
PREFIXES = {
    "region": ("REV_", "REG"),
    "product": ("REV_", "PROD", "VOLUME", "MIX", "PRICE", "OTHER"),
    "profit": ("REV_", "PROFIT_", "REG1", "PROD1"),
}
NEEDS = {"region": "REG1", "product": "PROD1", "profit": "PROFIT_CUR"}


def focus_facts(question: str, facts: dict) -> tuple[str, dict]:
    hits = [name for name, pattern in TOPICS.items() if re.search(pattern, question.lower())]
    # zero or several topics, or nothing to show for the topic: keep everything
    if len(hits) != 1 or NEEDS[hits[0]] not in facts:
        return "overall", facts
    focus = hits[0]
    return focus, {k: v for k, v in facts.items() if k.startswith(PREFIXES[focus])}