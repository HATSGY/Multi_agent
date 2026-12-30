"""Report module: assembles the report. No LLM."""
from app.analysis import clean
from app.contracts import WriterInput, WriterOutput
from app.llm_reviewer import figures
from app.research import source_lines
from app.review_checks import ID
from app.services.analytics import report_lines
from app.services.recommendations import detail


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
    details = []
    if inp.approved:
        lines += ["## Recommendations", ""]
        for r in inp.strategy.recommendations:
            why = fill(r.reason) or figures(r, facts)
            action = clean(fill(r.action)).rstrip(".")
            d = detail(r, action, facts, inp.analytics, inp.sources,
                       inp.quality.score if inp.quality else None)
            details.append(d)
            lines += [f"- **{action}.** {why} (Evidence: {', '.join(r.evidence)})",
                      f"  - Problem: {d.problem}",
                      f"  - Business impact: {d.impact}",
                      f"  - Priority: {d.priority}. Confidence: {d.confidence}. "
                      f"{d.confidence_basis}",
                      f"  - Expected outcome: {d.expected_outcome}",
                      f"  - Risks: {' '.join(d.risks)}",
                      f"  - How to check: {d.verification}"]
    if inp.anomalies:
        lines += ["", "## Anomalies", ""]
        lines += [f"- {a.severity.upper()} {a.segment.replace('|', '/')}: {a.reason} "
                  f"(score {a.score})" for a in inp.anomalies]
    lines += report_lines(inp.analytics)
    lines += source_lines(inp.sources, inp.research_note)
    lines += ["", "## Limits", ""]
    lines += [f"- Review: {inp.review}."]
    lines += [f"- {n}" for n in inp.notes]
    failed = f" (Gemini failed: {inp.fallback})" if inp.fallback else ""
    lines += [f"- Strategy source: {inp.mode}{failed}; attempts: {inp.attempts}."]
    if inp.customers:
        lines += ["", f"## Customers, {inp.customers['month']}", ""]
        lines += [f"- {s['segment'].title()}: {s['customers']} customers, "
                  f"revenue {s['revenue']:,.0f}"
                  + (" (previous month)" if s["segment"] == "lapsed" else "")
                  for s in inp.customers["segments"]]
        if inp.customers["top_fifth_share"] is not None:
            lines.append(f"- The top fifth of customers bring "
                         f"{inp.customers['top_fifth_share']}% of revenue in this file.")
    if inp.quality:
        q = inp.quality
        why = "; ".join(f"{k} -{v:g}" for k, v in q.penalties.items()) or "no penalties"
        lines += ["", "## Data quality", "", f"- Score {q.score}/100: {why}."]
    return WriterOutput(report="\n".join(lines), recommendations=details)
