import logging
import os
import re
import time
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app.agents.anomaly import anomaly
from app.agents.data_engineer import data_engineer
from app.analysis import analyse, clean
from app.llm import Recommendation, Strategy, gemini_strategy
from app.llm_reviewer import figures, llm_review
from app.manager import focus_facts
from app.research import research_section
from app.schemas import AgentStep
from app.services.analytics import analyse_history, report_lines

MAX_ATTEMPTS = 3
log = logging.getLogger("ops")
ID = re.compile(r"\{(\w+)\}")


class State(TypedDict, total=False):
    question: str
    df: Any
    raw: Any
    mapping: dict
    dayfirst: bool
    quality: Any
    anomalies: list
    analytics: dict
    research: list[str]
    notes: list[str]
    facts: dict
    strategy: Strategy
    feedback: list[str]
    attempts: int
    tokens: int
    mode: str
    focus: str
    review: str
    report: str
    approved: bool
    final: bool
    trace: list[dict]


def rule_strategy(facts: dict) -> Strategy:
    recs = []
    for key, f in facts.items():
        if re.fullmatch(r"(REG|PROD)1", key):
            recs.append(Recommendation(
                action=f"Investigate the fall in {f['name']}",
                reason=f"Revenue there changed by {{{key}}}. Check stock, pricing and promotions "
                       "as possible causes (hypotheses).",
                evidence=[key]))
    if not recs:
        recs.append(Recommendation(action="Keep monitoring", evidence=["REV_CHANGE"],
                                   reason="No region or product fell. Change: {REV_CHANGE}."))
    return Strategy(recommendations=recs)


def analyst(s: State):
    focus, facts = focus_facts(s["question"], analyse(s["df"]))
    return {"facts": facts, "focus": focus, "analytics": analyse_history(s["df"])}


def strategist(s: State):
    attempts = s.get("attempts", 0) + 1
    tokens = s.get("tokens", 0)
    if os.getenv("GEMINI_API_KEY") and os.getenv("GEMINI_MODEL"):
        try:
            result, used = gemini_strategy(s["question"], s["facts"], s.get("feedback", []))
            return {"strategy": result, "attempts": attempts, "tokens": tokens + used,
                    "mode": "Gemini"}
        except Exception as e:  # any API or parsing failure falls back to rules
            log.warning("Gemini failed: %s", type(e).__name__)
    return {"strategy": rule_strategy(s["facts"]), "attempts": attempts, "mode": "rules"}


def research(s: State):
    lines = research_section(s["facts"])
    skipped = any("Not performed" in line for line in lines)
    return {"research": lines, **({"status": "skipped"} if skipped else {})}


def check(strategy: Strategy, facts: dict) -> list[str]:
    errors = [] if strategy.recommendations else ["No recommendations"]
    for i, r in enumerate(strategy.recommendations, 1):
        text = f"{r.action} {r.reason}"
        if not r.evidence or set(r.evidence) - set(facts):
            errors.append(f"Recommendation {i}: missing or unknown evidence")
        if set(ID.findall(text)) - set(facts):
            errors.append(f"Recommendation {i}: unknown fact ID")
        # names such as 'SKU 12' come from labels; all other digits are rejected
        bare = ID.sub("", text)
        for f in facts.values():
            if any(c.isalpha() for c in f.get("name", "")):
                bare = bare.replace(f["name"], "")
        if ID.search(r.action):
            errors.append(f"Recommendation {i}: puts a figure inside the action")
        claim = bare.lower()
        fell = any(facts.get(k, {}).get("raw", 0) < 0 for k in r.evidence)
        if fell and re.search(r"\b(rose|risen|increased|grew|grown|doubled|tripled)\b", claim):
            errors.append(f"Recommendation {i}: says a rise where the evidence shows a fall")
        if (re.search(r"\b(because|due to|caused by|driven by|as a result of)\b", claim)
                and not re.search(r"\b(may|might|could|possibl\w*|hypothes\w*)\b", claim)):
            errors.append(f"Recommendation {i}: states an unproven cause as fact")
        words = r"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|lakh"
        if re.search(rf"\d|\b({words}|million|crore|billion)s?\b", bare, re.I):
            errors.append(f"Recommendation {i}: contains a typed number")
    return errors


def reviewer(s: State):
    errors = check(s["strategy"], s["facts"])
    if errors:
        return {"feedback": errors, "approved": False, "review": "failed code checks"}
    if s["mode"] != "Gemini":
        return {"feedback": [], "approved": True, "review": "code checks only"}
    return llm_review(s)


def route(s: State) -> str:
    return "writer" if s["approved"] or s.get("final") or s["attempts"] >= MAX_ATTEMPTS else "strategist"


def writer(s: State):
    facts = s["facts"]
    def fill(t):
        return ID.sub(lambda m: facts.get(m[1], {}).get("value", "[unverified]"), t)
    lines = ["# Sales intelligence report", "", f"**Question:** {clean(s['question'])}", ""]
    if not s["approved"]:
        lines += ["> **NOT APPROVED:** recommendations failed checks and were withheld.", ""]
    lines += ["## Measured results", "", "| ID | Measure | Value |", "|---|---|---|"]
    lines += [f"| {k} | {f['label'].replace('|', '/')} | {f['value']} |" for k, f in facts.items()]
    lines += ["", "These figures show what changed, not why.", ""]
    if s["approved"]:
        lines += ["## Recommendations", ""]
        for r in s["strategy"].recommendations:
            lines += [f"- **{clean(fill(r.action)).rstrip('.')}.** {fill(r.reason) or figures(r, facts)} (Evidence: {', '.join(r.evidence)})"]
    if s.get("anomalies"):
        lines += ["", "## Anomalies", ""]
        lines += [f"- {a.severity.upper()} {a.segment.replace('|', '/')}: {a.reason} "
                  f"(score {a.score})" for a in s["anomalies"]]
    lines += report_lines(s["analytics"])
    lines += s.get("research", [])
    lines += ["", "## Limits", ""]
    lines += [f"- Review: {s['review']}."]
    lines += [f"- {n}" for n in s.get("notes", [])]
    lines += [f"- Strategy source: {s['mode']}; attempts: {s['attempts']}."]
    return {"report": "\n".join(lines)}


def describe(name: str, out: dict) -> str:
    """One line on what an agent contributed."""
    if name == "data_engineer" and "df" in out:
        return f"{len(out['df'])} clean rows, {len(out['notes'])} notes"
    if name == "analyst":
        return f"{len(out['facts'])} measured facts"
    if name == "anomaly":
        return f"{len(out.get('anomalies', []))} anomalies"
    if name == "strategist" and "strategy" in out:
        return f"{len(out['strategy'].recommendations)} recommendations ({out.get('mode', '')})"
    if name == "reviewer":
        reasons = "; ".join(out.get("feedback") or [])
        verdict = "approved" if out.get("approved") else "rejected"
        return f"{verdict}: {reasons}" if reasons else f"{verdict}: {out.get('review', '')}"
    return ""


def run_agent(name, fn, optional=False):
    """Trace each agent. An optional agent may fail without stopping the run."""
    def node(s: State):
        start = time.perf_counter()
        before = s.get("tokens", 0)

        def record(status, out, error=""):
            step = AgentStep(
                agent=name, status=status, error=error[:100],
                seconds=round(time.perf_counter() - start, 3),
                tokens=max(0, out.get("tokens", before) - before),
                detail=("" if status == "failed" else describe(name, out))[:1000])
            log.info("agent_step %s", step.model_dump_json(exclude={"detail"}))
            return s.get("trace", []) + [step.model_dump()]

        try:
            out = dict(fn(s))
        except Exception as e:
            trace = record("failed", {}, type(e).__name__)
            if not optional:
                e.trace = trace  # lets the API save how far the run got
                raise
            return {"trace": trace}
        status = out.pop("status", "done")
        return {**out, "trace": record(status, out)}
    return node


def build():
    g = StateGraph(State)
    for name, fn, optional in [
            ("data_engineer", data_engineer, False), ("analyst", analyst, False),
            ("anomaly", anomaly, True), ("research", research, True),
            ("strategist", strategist, False), ("reviewer", reviewer, False),
            ("writer", writer, False)]:
        g.add_node(f"{name}_agent", run_agent(name, fn, optional))
    order = ["data_engineer", "analyst", "anomaly", "research", "strategist", "reviewer"]
    g.add_edge(START, "data_engineer_agent")
    for a, b in zip(order, order[1:]):
        g.add_edge(f"{a}_agent", f"{b}_agent")
    g.add_conditional_edges("reviewer_agent", lambda s: f"{route(s)}_agent",
                            ["strategist_agent", "writer_agent"])
    g.add_edge("writer_agent", END)
    return g.compile()
