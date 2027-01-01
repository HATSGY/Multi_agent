"""Agent 2: deterministic KPIs and history. No LLM."""
from app.analysis import analyse, per_day
from app.contracts import AnalystInput, AnalystOutput
from app.manager import focus_facts
from app.services.analytics import analyse_history


def analyst(inp: AnalystInput) -> AnalystOutput:
    found = analyse(inp.df)
    if inp.daily:
        found |= per_day(inp.df)
    focus, facts = focus_facts(inp.question, found)
    return AnalystOutput(facts=facts, focus=focus, analytics=analyse_history(inp.df))
