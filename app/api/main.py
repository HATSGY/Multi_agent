"""REST API over the agent workflow."""
import hashlib
import io
import json
import logging
import zipfile
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import (
    APIRouter,
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Response,
    UploadFile,
)
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.adapter import guess, read_file
from app.analysis import DataError, clean
from app.api import accounts, ops
from app.api.common import Page, audit, throttle
from app.api.hardening import harden
from app.api.security import current_user, require
from app.core import config, logs
from app.db.models import (
    AgentStep,
    Dataset,
    Organisation,
    RecommendationRecord,
    ResearchSource,
    Run,
    now,
)
from app.db.session import get_db
from app.services.crypto import cipher, seal
from app.services.execution import execute
from app.services.export import recommendations_csv
from app.services.maintenance import delete_dataset, purge_expired, recover_interrupted

logs.setup()
log = logging.getLogger("api")


@asynccontextmanager
async def lifespan(_: FastAPI):
    config.jwt_secret()  # refuse to start, rather than fail at the first login
    config.agent_timeout()
    config.run_mode()
    config.retention_days()
    cipher()
    sessions = app.dependency_overrides.get(get_db, get_db)()
    db = next(sessions)
    recover_interrupted(db)
    purge_expired(db)
    sessions.close()
    yield


app = FastAPI(title="Multi-Agent BI API", lifespan=lifespan)
harden(app)
router = APIRouter()
router.include_router(accounts.router)
app.include_router(ops.router)


class NewRun(BaseModel):
    question: str = Field("Why did sales change?", min_length=1, max_length=500)
    mapping: dict[str, str | None] | None = None
    dayfirst: bool | None = None  # None: detect from the file
    last_month_complete: bool = False  # the user confirms a month that ends early


@router.get("/health")
def health(db=Depends(get_db)):
    db.execute(select(1))
    return {"status": "ok"}


@router.get("/ready")
def ready(db=Depends(get_db)):
    """Healthy means the process answers; ready means the schema is in place too."""
    try:
        db.execute(select(Organisation.id).limit(1))
    except SQLAlchemyError:
        raise HTTPException(503, "Database is not migrated or not reachable") from None
    return {"status": "ready"}


@router.post("/datasets", status_code=201)
def upload(file: UploadFile, user=Depends(require("analyst")), db=Depends(get_db)):
    throttle(db, f"upload:{user.id}")
    # a display name only: no folders or control characters
    name = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(c for c in name if c.isprintable())[-200:]
    if not name.lower().endswith((".csv", ".xlsx", ".parquet")):
        raise HTTPException(415, "Upload a .csv, .xlsx or .parquet file")
    content = file.file.read(config.MAX_UPLOAD_BYTES + 1)
    if len(content) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(413, "File is too large")
    table = parse(name, content)
    data = Dataset(user_id=user.id, org_id=user.org_id, filename=name, content=seal(content))
    db.add(data)
    db.flush()
    audit(db, user, "dataset.upload", data.id)
    db.commit()
    return {"id": data.id, "rows": len(table), "columns": [str(c) for c in table.columns],
            "mapping": guess(table.columns),
            "preview": json.loads(table.head(5).to_json(orient="records", date_format="iso"))}


def parse(name: str, content: bytes):
    if name.lower().endswith(".xlsx") and zipfile.is_zipfile(io.BytesIO(content)):
        with zipfile.ZipFile(io.BytesIO(content)) as z:  # a small file can unpack to gigabytes
            if len(z.infolist()) > 1000:
                raise HTTPException(413, "Workbook has too many parts")
            if sum(i.file_size for i in z.infolist()) > config.MAX_UNZIPPED_BYTES:
                raise HTTPException(413, "Workbook is too large when unpacked")
    buffer = io.BytesIO(content)
    buffer.name = name
    try:
        return read_file(buffer)
    except DataError as e:
        raise HTTPException(422, str(e)) from None
    except Exception:
        raise HTTPException(422, "Could not read the file") from None


@router.post("/datasets/{dataset_id}/runs", status_code=201)
def start_run(dataset_id: int, body: NewRun, response: Response,
              user=Depends(require("analyst")), db=Depends(get_db),
              idempotency_key: str | None = Header(None, min_length=8, max_length=100)):
    throttle(db, f"run:{user.id}")
    data = db.get(Dataset, dataset_id)
    if not data or data.org_id != user.org_id:
        raise HTTPException(404, "Dataset not found")
    request_hash = hashlib.sha256(
        json.dumps([dataset_id, body.model_dump()], sort_keys=True).encode()).hexdigest()

    def earlier():
        """The run already started with this key, if any."""
        if not idempotency_key:
            return None
        found = db.scalar(select(Run).where(Run.user_id == user.id,
                                            Run.idempotency_key == idempotency_key))
        if found and found.request_hash != request_hash:
            raise HTTPException(409, "This Idempotency-Key was used for a different request")
        return found

    if found := earlier():
        return show(found)
    owner, org = user.id, user.org_id
    queued = config.run_mode() == "worker"
    # held until commit, so the file cannot be deleted while its run is being created
    if not db.scalar(select(Dataset.id).where(Dataset.id == dataset_id).with_for_update()):
        raise HTTPException(404, "Dataset not found")
    run = Run(user_id=owner, org_id=org, dataset_id=dataset_id, question=body.question,
              idempotency_key=idempotency_key, request_hash=request_hash,
              request=body.model_dump(exclude={"question"}),
              status="queued" if queued else "running", started_at=None if queued else now())
    db.add(run)
    try:
        db.flush()
        audit(db, user, "run.start", run.id)
        db.commit()
    except IntegrityError:  # an identical request arrived at the same moment
        db.rollback()
        if found := earlier():
            return show(found)
        raise
    if queued:
        response.status_code = 202
    else:
        execute(db, run)
    return show(run)


@router.get("/datasets")
def list_datasets(page: Page = Depends(), user=Depends(current_user), db=Depends(get_db)):
    query = select(Dataset).where(Dataset.org_id == user.org_id).order_by(Dataset.id.desc())
    return [{"id": d.id, "filename": d.filename, "created_at": d.created_at}
            for d in page.rows(db, query)]


@router.delete("/datasets/{dataset_id}", status_code=204)
def remove_dataset(dataset_id: int, user=Depends(require("admin")), db=Depends(get_db)):
    """Removes the file, its runs, reports, sources and recommendations. Cannot be undone."""
    found = db.scalar(select(Dataset.id).where(
        Dataset.id == dataset_id, Dataset.org_id == user.org_id).with_for_update())
    if not found:
        raise HTTPException(404, "Dataset not found")
    if not delete_dataset(db, dataset_id):
        raise HTTPException(409, "An analysis of this file is still running; try again later")
    audit(db, user, "dataset.delete", dataset_id)
    db.commit()


def decision_of(run: Run) -> str:
    """pending until a person decides; withheld or failed runs have nothing to decide."""
    if run.decision:
        return run.decision
    return "pending" if run.status == "done" and (run.result or {}).get("approved") \
        else "not_required"


def show(run: Run, full: bool = True) -> dict:
    out = {"id": run.id, "dataset_id": run.dataset_id, "question": run.question,
           "status": run.status, "error": run.error, "tokens": run.tokens,
           "cost": config.cost(run.tokens),
           "created_at": run.created_at}
    if full:
        out["result"] = run.result
        out["decision"] = decision_of(run)
        out["decision_comment"] = run.decision_comment
        out["decided_at"] = run.decided_at
        if run.result:  # the stored report stays as written; the sign-off is added on reading
            verdict = {"pending": "Not yet reviewed by a person.",
                       "approved": "Approved by an admin.",
                       "rejected": "Rejected by an admin. Do not act on the "
                                   "recommendations."}.get(decision_of(run))
            if verdict:
                note = clean(run.decision_comment)
                out["result"] = {**run.result, "report": run.result["report"]
                                 + f"\n\n## Human decision\n\n- {verdict}"
                                 + (f"\n- Comment: {note}" if note else "")}
        keys = ("agent", "status", "seconds", "error", "tokens", "detail")
        out["steps"] = [{k: getattr(s, k) for k in keys} for s in run.steps]
    return out


@router.get("/runs")
def list_runs(page: Page = Depends(), user=Depends(current_user), db=Depends(get_db)):
    recover_interrupted(db)
    query = select(Run).where(Run.org_id == user.org_id).order_by(Run.id.desc())
    return [show(r, full=False) for r in page.rows(db, query)]


@router.get("/recommendations")
def list_recommendations(priority: Literal["high", "medium", "low"] | None = None,
                         page: Page = Depends(), user=Depends(current_user), db=Depends(get_db)):
    query = select(RecommendationRecord).where(RecommendationRecord.org_id == user.org_id)
    if priority:
        query = query.where(RecommendationRecord.priority == priority)
    rows = page.rows(db, query.order_by(RecommendationRecord.id.desc()))
    return [{"run_id": r.run_id, **r.detail} for r in rows]


@router.get("/sources")
def list_sources(page: Page = Depends(), user=Depends(current_user), db=Depends(get_db)):
    query = select(ResearchSource).where(ResearchSource.org_id == user.org_id)
    keys = ("run_id", "fact_id", "url", "title", "domain", "published", "retrieved", "relevance")
    return [{k: getattr(r, k) for k in keys}
            for r in page.rows(db, query.order_by(ResearchSource.id.desc()))]


@router.get("/metrics")
def metrics(user=Depends(current_user), db=Depends(get_db)):
    """Totals for the organisation's runs."""
    mine = Run.org_id == user.org_id
    total, done, tokens = db.execute(select(
        func.count(Run.id), func.count(Run.id).filter(Run.status == "done"),
        func.coalesce(func.sum(Run.tokens), 0)).where(mine)).one()
    rows = db.execute(select(
        AgentStep.agent, func.count(AgentStep.id),
        func.count(AgentStep.id).filter(AgentStep.status == "failed"),
        func.avg(AgentStep.seconds), func.sum(AgentStep.tokens))
        .join(Run, Run.id == AgentStep.run_id).where(mine)
        .group_by(AgentStep.agent).order_by(func.min(AgentStep.id)))
    return {"runs": total, "succeeded": done, "tokens": tokens, "cost": config.cost(tokens),
            "agents": [{"agent": a, "calls": c, "failed": f, "avg_seconds": round(float(s), 3),
                        "tokens": int(t)} for a, c, f, s, t in rows]}


@router.get("/runs/{run_id}")
def get_run(run_id: int, user=Depends(current_user), db=Depends(get_db)):
    run = db.get(Run, run_id)
    if not run or run.org_id != user.org_id:
        raise HTTPException(404, "Run not found")
    return show(run)


@router.get("/runs/{run_id}/recommendations.csv")
def export_recommendations(run_id: int, user=Depends(current_user), db=Depends(get_db)):
    run = db.get(Run, run_id)
    if not run or run.org_id != user.org_id:
        raise HTTPException(404, "Run not found")
    items = (run.result or {}).get("recommendations", [])
    audit(db, user, "run.export", run.id)
    db.commit()
    return Response(recommendations_csv(items, decision_of(run)), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="run-{run.id}.csv"'})


class Decision(BaseModel):
    decision: Literal["approved", "rejected"]
    comment: str = Field("", max_length=500)


@router.post("/runs/{run_id}/decision")
def decide(run_id: int, body: Decision, user=Depends(require("admin")), db=Depends(get_db)):
    run = db.get(Run, run_id)
    if not run or run.org_id != user.org_id:
        raise HTTPException(404, "Run not found")
    if decision_of(run) == "not_required":
        raise HTTPException(409, "This run has no approved recommendations to decide on")
    # conditional update: of two simultaneous decisions only one can win
    changed = db.execute(update(Run).where(Run.id == run.id, Run.decision == "").values(
        decision=body.decision, decision_comment=body.comment, decided_at=now(),
        decided_by=user.id).execution_options(synchronize_session=False))
    if changed.rowcount:
        audit(db, user, f"run.{body.decision}", run.id)
    db.commit()
    if not changed.rowcount:
        raise HTTPException(409, "A decision was already recorded")
    db.refresh(run)
    log.info("decision run=%s user=%s %s", run.id, user.id, body.decision)
    return show(run)


app.include_router(router, prefix="/v1")
app.include_router(router, include_in_schema=False)  # unversioned paths, kept for old clients
