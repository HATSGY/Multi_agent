"""Report module: assembles the report. No LLM."""
from app.analysis import clean
from app.contracts import WriterInput, WriterOutput
from app.llm_reviewer import figures
from app.review_checks import ID
from app.services.analytics import report_lines


def writer(inp: WriterInput) -> WriterOutput:
    facts = inp.facts

    def fill(t):
        return ID.sub(lambda m: facts[m[1]]["value"] if m[1] in facts else "[unverified]", t)
    lines = ["# Sales intelligence report", "", f"**Question:** {clean(inp.question)}", ""]
    if not inp.approved:
        lines += ["> **NOT APPROVED:** recommendations failed checks and were withheld.", ""]
    lines += ["## Measured results", "", "| ID | Measure | Value |", "|---|---|---|"]
    lines += [f"| {k} | {f['label'].replace('|', '/')} | {f['value']} |" for k, f in facts.items()]
    lines += ["", "These figures show what changed, not why.", ""]
    if inp.approved:
        lines += ["## Recommendations", ""]
        for r in inp.strategy.recommendations:
            why = fill(r.reason) or figures(r, facts)
            lines += [f"- **{clean(fill(r.action)).rstrip('.')}.** {why} "
                      f"(Evidence: {', '.join(r.evidence)})"]
    if inp.anomalies:
        lines += ["", "## Anomalies", ""]
        lines += [f"- {a.severity.upper()} {a.segment.replace('|', '/')}: {a.reason} "
                  f"(score {a.score})" for a in inp.anomalies]
    lines += report_lines(inp.analytics)
    lines += inp.research
    lines += ["", "## Limits", ""]
    lines += [f"- Review: {inp.review}."]
    lines += [f"- {n}" for n in inp.notes]
    failed = f" (Gemini failed: {inp.fallback})" if inp.fallback else ""
    lines += [f"- Strategy source: {inp.mode}{failed}; attempts: {inp.attempts}."]
    return WriterOutput(report="\n".join(lines))
