"""Agent 4: external sources, each linked to a finding."""
from app.contracts import ResearchInput, ResearchOutput
from app.research import find_sources


def research(inp: ResearchInput) -> ResearchOutput:
    sources, note = find_sources(inp.facts)
    return ResearchOutput(sources=sources, research_note=note,
                          status="skipped" if note.startswith("Not performed") else "done")
