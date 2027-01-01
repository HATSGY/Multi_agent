"""Runs one stored analysis request. Used by the API (inline) and by the worker."""
import io
import json
import logging
import traceback

from app.adapter import ambiguous_dates, day_first, guess, read_file
from app.analysis import DataError
from app.db.models import AgentStep, Dataset, RecommendationRecord, ResearchSource, Run
from app.graph import RUN_ID, AgentTimeout, build
from app.services.crypto import unseal

log = logging.getLogger("ops")


def analyse(filename: str, content: bytes, question: str, request: dict) -> dict:
    buffer = io.BytesIO(content)
    buffer.name = filename
    raw = read_file(buffer)
    mapping = request.get("mapping") or guess(raw.columns)
    dayfirst = request.get("dayfirst")
    if dayfirst is None:
        date = raw[mapping["date"]] if mapping.get("date") in raw else None
        if date is not None and ambiguous_dates(date):
            raise DataError("Dates such as 06/07/2026 can be read two ways. "
                            "Choose the date order and run again")
        dayfirst = True if date is None else day_first(date)
    return build().invoke({"question": question, "raw": raw, "mapping": mapping,
                           "dayfirst": dayfirst,
                           "last_month_complete": bool(request.get("last_month_complete"))})


def result_of(out: dict) -> dict:
    result = {
        "report": out["report"], "facts": out["facts"], "analytics": out["analytics"],
        "anomalies": [a.model_dump() for a in out.get("anomalies", [])],
        "approved": out["approved"], "review": out["review"], "mode": out["mode"],
        "quality": out["quality"].model_dump() if out.get("quality") else None,
        "customers": out.get("customers"),
        "recommendations": [d.model_dump() for d in out["recommendations"]],
        "sources": [s.model_dump() for s in out.get("sources", [])],
        "research_note": out.get("research_note", "")}
    return json.loads(json.dumps(
        result, default=lambda o: o.item() if hasattr(o, "item") else str(o)))


def execute(db, run: Run):
    """Always leaves the run done or failed, with the steps it got through."""
    RUN_ID.set(str(run.id))
    try:
        data = db.get(Dataset, run.dataset_id)
        out = analyse(data.filename, unseal(data.content), run.question, run.request or {})
        result = result_of(out)
        run.result, run.tokens, run.status = result, out.get("tokens", 0), "done"
        run.steps = [AgentStep(**step) for step in out["trace"]]
        db.add_all([ResearchSource(run_id=run.id, org_id=run.org_id, **s)
                    for s in result["sources"]])
        db.add_all([RecommendationRecord(
            run_id=run.id, org_id=run.org_id, position=i, priority=d["priority"],
            confidence=d["confidence"], detail=d)
            for i, d in enumerate(result["recommendations"])])
    except Exception as e:
        expected = isinstance(e, (DataError, AgentTimeout))
        if not expected:
            # where it failed, but not the message: that can quote rows from the file
            where = "".join(traceback.format_tb(e.__traceback__))
            log.error("Run %s failed with %s\n%s", run.id, type(e).__name__, where)
        run.status = "failed"
        run.error = str(e)[:500] if expected else type(e).__name__
        run.steps = [AgentStep(**step) for step in getattr(e, "trace", [])]
    db.commit()
