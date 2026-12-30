"""Agent 6: code checks first, then a second LLM opinion on Gemini advice."""
from app.contracts import ReviewerInput, ReviewerOutput
from app.llm_reviewer import llm_review
from app.review_checks import check


def reviewer(inp: ReviewerInput) -> ReviewerOutput:
    segments = tuple(str(row[key]) for key, rows in (
        ("region", inp.analytics["regions"]), ("product", inp.analytics["products"]))
        for row in rows)
    errors = check(inp.strategy, inp.facts, segments)
    if errors:
        return ReviewerOutput(approved=False, feedback=errors, review="failed code checks",
                              tokens=inp.tokens)
    if inp.mode != "Gemini":
        return ReviewerOutput(approved=True, feedback=[], review="code checks only",
                              tokens=inp.tokens)
    return ReviewerOutput(**{"tokens": inp.tokens, **llm_review(dict(inp))})
