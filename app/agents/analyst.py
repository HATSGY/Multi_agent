"""Agent 2: deterministic KPIs and history. No LLM."""
from app.analysis import analyse
from app.contracts import AnalystInput, AnalystOutput
from app.manager import focus_facts
from app.services.analytics import analyse_history


def analyst(inp: AnalystInput) -> AnalystOutput:
    focus, facts = focus_facts(inp.question, analyse(inp.df, inp.daily))
    return AnalystOutput(facts=facts, focus=focus, analytics=analyse_history(inp.df))
