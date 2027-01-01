"""Orchestration only: order, routing, validation and tracing of the agents."""
import logging
import threading
import time
from collections.abc import Callable
from contextvars import ContextVar, copy_context
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from app import contracts as c
from app.agents.analyst import analyst
from app.agents.anomaly import anomaly
from app.agents.data_engineer import data_engineer
from app.agents.research import research
from app.agents.reviewer import reviewer
from app.agents.strategist import strategist
from app.agents.writer import writer
from app.core import config, deadline
from app.llm import Strategy
from app.schemas import AgentStep

MAX_ATTEMPTS = 3
MAX_STEPS = 20  # the longest valid path is 12; this stops a routing bug from looping
RUN_ID: ContextVar[str] = ContextVar("run_id", default="-")  # ties log lines to a run
log = logging.getLogger("ops")


class AgentTimeout(Exception):
    pass


def call_with_timeout(name: str, fn: Callable[[Any], c.Output], inp: Any) -> c.Output:
    """Python cannot kill a thread: a late agent is abandoned and its result ignored."""
    seconds = config.agent_timeout()
    done: list = []
    failed: list = []
    with deadline.within(seconds):
        context = copy_context()  # the agent thread sees its deadline

    def work():
        try:
            done.append(context.run(fn, inp))
        except BaseException as e:
            failed.append(e)

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(seconds)
    if thread.is_alive():
        raise AgentTimeout(f"The {name} agent took longer than {seconds:g} seconds")
    if failed:
        raise failed[0]
    return done[0]


class State(TypedDict, total=False):
    question: str
    df: Any
    raw: Any
    mapping: dict
    dayfirst: bool
    last_month_complete: bool
    daily: bool
    quality: Any
    customers: dict | None
    anomalies: list
    analytics: dict
    sources: list
    research_note: str
    recommendations: list
    notes: list[str]
    facts: dict
    strategy: Strategy
    feedback: list[str]
    attempts: int
    tokens: int
    mode: str
    fallback: str
    focus: str
    review: str
    report: str
    approved: bool
    final: bool
    trace: list[dict]


def route(s: State) -> str:
    return "writer" if s["approved"] or s.get("final") or s["attempts"] >= MAX_ATTEMPTS else "strategist"


def describe(name: str, out: dict) -> str:
    """One line on what an agent contributed."""
    if name == "data_engineer" and "df" in out:
        return f"{len(out['df'])} clean rows, {len(out['notes'])} notes"
    if name == "analyst":
        return f"{len(out['facts'])} measured facts"
    if name == "research" and out.get("sources"):
        return f"{len(out['sources'])} sources"
    if name == "anomaly":
        return f"{len(out.get('anomalies', []))} anomalies"
    if name == "strategist" and "strategy" in out:
        failed = f", Gemini failed: {out['fallback']}" if out.get("fallback") else ""
        return (f"{len(out['strategy'].recommendations)} recommendations "
                f"({out.get('mode', '')}{failed})")
    if name == "reviewer":
        reasons = "; ".join(out.get("feedback") or [])
        verdict = "approved" if out.get("approved") else "rejected"
        return f"{verdict}: {reasons}" if reasons else f"{verdict}: {out.get('review', '')}"
    return ""


def run_agent(name: str, fn: Callable[[Any], c.Output], contract: type[c.Contract],
              optional: bool = False):
    """Validate, run and trace one agent. An optional agent may fail without stopping."""
    def node(s: State):
        start = time.perf_counter()
        before = s.get("tokens", 0)

        def record(status, out, error=""):
            step = AgentStep(
                agent=name, status=status, error=error[:100],
                seconds=round(time.perf_counter() - start, 3),
                tokens=max(0, out.get("tokens", before) - before),
                detail=("" if status == "failed" else describe(name, out))[:1000])
            log.info("agent_step run=%s %s", RUN_ID.get(),
                     step.model_dump_json(exclude={"detail"}))
            return s.get("trace", []) + [step.model_dump()]

        try:
            inp = contract.model_validate(
                {k: v for k, v in s.items() if k in contract.model_fields})
            result = call_with_timeout(name, fn, inp)
            # only what the agent set reaches the shared state
            out = {k: getattr(result, k) for k in result.model_fields_set if k != "status"}
        except Exception as e:
            trace = record("failed", {}, type(e).__name__)
            if not optional:
                setattr(e, "trace", trace)  # lets the API save how far the run got
                raise
            return {"trace": trace}
        return {**out, "trace": record(result.status, out)}
    return node


AGENTS: list[tuple[str, Callable[[Any], c.Output], type[c.Contract], bool]] = [
    ("data_engineer", data_engineer, c.DataEngineerInput, False),
    ("analyst", analyst, c.AnalystInput, False),
    ("anomaly", anomaly, c.AnomalyInput, True),
    ("research", research, c.ResearchInput, True),
    ("strategist", strategist, c.StrategistInput, False),
    ("reviewer", reviewer, c.ReviewerInput, False),
    ("writer", writer, c.WriterInput, False),
]


def build():
    g = StateGraph(State)
    for name, fn, contract, optional in AGENTS:
        g.add_node(f"{name}_agent", run_agent(name, fn, contract, optional))
    order = [name for name, *_ in AGENTS if name != "writer"]
    g.add_edge(START, f"{order[0]}_agent")
    for a, b in zip(order, order[1:]):
        g.add_edge(f"{a}_agent", f"{b}_agent")
    g.add_conditional_edges("reviewer_agent", lambda s: f"{route(s)}_agent",
                            ["strategist_agent", "writer_agent"])
    g.add_edge("writer_agent", END)
    return g.compile().with_config(recursion_limit=MAX_STEPS)
