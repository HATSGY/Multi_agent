"""Agent 4: external reading links."""
from app.contracts import ResearchInput, ResearchOutput
from app.research import research_section


def research(inp: ResearchInput) -> ResearchOutput:
    lines = research_section(inp.facts)
    skipped = any("Not performed" in line for line in lines)
    return ResearchOutput(research=lines, status="skipped" if skipped else "done")
