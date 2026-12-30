"""REST API over the agent workflow."""
import hashlib
import io
import json
import logging
import time
import zipfile
from collections import defaultdict
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Request, UploadFile
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app.adapter import ambiguous_dates, day_first, guess, read_file
from app.analysis import DataError, clean
from app.api.security import current_user, hash_password, make_token, verify
from app.core import config
from app.db.models import AgentStep, Dataset, Run, User, now
from app.db.session import get_db
from app.graph import RUN_ID, AgentTimeout, build

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("api")


@asynccontextmanager
async def lifespan(_: FastAPI):
    config.jwt_secret()  # refuse to start, rather than fail at the first login
    config.agent_timeout()
    sessions = app.dependency_overrides.get(get_db, get_db)()
    recover_interrupted(next(sessions))
    sessions.close()
    yield


app = FastAPI(title="Multi-Agent BI API", lifespan=lifespan)
router = APIRouter()
attempts: dict[str, list[float]] = defaultdict(list)  # per process only
DUMMY_HASH = hash_password("no such user")


class NewUser(BaseModel):
    username: str = Field(min_length=3, max_length=50)
    password: str = Field(min_length=8, max_length=128)


class NewRun(BaseModel):
    question: str = Field("Why did sales change?", min_length=1, max_length=500)
    mapping: dict[str, str | None] | None = None
    dayfirst: bool | None = None  # None: detect from the file


def recover_interrupted(db):
    """A run whose process died would otherwise show as running for ever."""
    cutoff = now() - timedelta(seconds=config.STALE_RUN_SECONDS)
    db.execute(update(Run).where(Run.status == "running", Run.created_at < cutoff)
               .values(status="failed", error="Interrupted before it finished; run it again")
               .execution_options(synchronize_session=False))
    db.commit()


def throttle(key: str):
    """At most 10 calls a minute for one key."""
    cutoff = time.time() - 60
    attempts[key] = [t for t in attempts[key] if t > cutoff]
    if len(attempts[key]) >= 10:
        raise HTTPException(429, "Too many attempts; wait a minute")
    attempts[key].append(time.time())


def limit(request: Request):
    throttle(f"ip:{request.client.host if request.client else 'unknown'}")


@router.get("/health")
def health(db=Depends(get_db)):
    db.execute(select(1))
    return {"status": "ok"}


@router.post("/auth/register", status_code=201, dependencies=[Depends(limit)])
def register(body: NewUser, db=Depends(get_db)):
    if not config.ALLOW_REGISTRATION:
        raise HTTPException(403, "Registration is closed")
    user = User(username=body.username, password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        raise HTTPException(409, "Username already taken") from None
    return {"id": user.id}


@router.post("/auth/login", dependencies=[Depends(limit)])
def login(form: OAuth2PasswordRequestForm = Depends(), db=Depends(get_db)):
    user = db.scalar(select(User).where(User.username == form.username))
    # hash even for unknown names, so timing does not reveal which accounts exist
    stored = user.password_hash if user else DUMMY_HASH
    if not verify(form.password, stored) or not user:
        raise HTTPException(401, "Wrong username or password")
    return {"access_token": make_token(user.id), "token_type": "bearer"}


@router.post("/datasets", status_code=201)
def upload(file: UploadFile, user=Depends(current_user), db=Depends(get_db)):
    throttle(f"upload:{user.id}")
    name = (file.filename or "")[-200:]
    if not name.lower().endswith((".csv", ".xlsx", ".parquet")):
        raise HTTPException(415, "Upload a .csv, .xlsx or .parquet file")
    content = file.file.read(config.MAX_UPLOAD_BYTES + 1)
    if len(content) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(413, "File is too large")
    table = parse(name, content)
    data = Dataset(user_id=user.id, filename=name, content=content)
    db.add(data)
    db.commit()
    return {"id": data.id, "rows": len(table), "columns": [str(c) for c in table.columns],
            "mapping": guess(table.columns),
            "preview": json.loads(table.head(5).to_json(orient="records", date_format="iso"))}


def parse(name: str, content: bytes):
    if name.lower().endswith(".xlsx") and zipfile.is_zipfile(io.BytesIO(content)):
        with zipfile.ZipFile(io.BytesIO(content)) as z:  # a small file can unpack to gigabytes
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
def start_run(dataset_id: int, body: NewRun, user=Depends(current_user), db=Depends(get_db),
              idempotency_key: str | None = Header(None, min_length=8, max_length=100)):
    throttle(f"run:{user.id}")
    data = db.get(Dataset, dataset_id)
    if not data or data.user_id != user.id:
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
    raw = parse(data.filename, data.content)
    mapping = body.mapping or guess(raw.columns)
    owner = user.id
    run = Run(user_id=owner, dataset_id=data.id, question=body.question,
              idempotency_key=idempotency_key, request_hash=request_hash)
    db.add(run)
    try:
        db.commit()
    except IntegrityError:  # an identical request arrived at the same moment
        db.rollback()
        if found := earlier():
            return show(found)
        raise
    RUN_ID.set(str(run.id))
    try:
        dayfirst = body.dayfirst
        if dayfirst is None:
            date = raw[mapping["date"]] if mapping.get("date") in raw else None
            if date is not None and ambiguous_dates(date):
                raise DataError("Dates such as 06/07/2026 can be read two ways. "
                                "Choose the date order and run again")
            dayfirst = True if date is None else day_first(date)
        out = build().invoke({"question": body.question, "raw": raw, "mapping": mapping,
                              "dayfirst": dayfirst})
        result = {
            "report": out["report"], "facts": out["facts"], "analytics": out["analytics"],
            "anomalies": [a.model_dump() for a in out.get("anomalies", [])],
            "approved": out["approved"], "review": out["review"], "mode": out["mode"],
            "quality": out["quality"].model_dump() if out.get("quality") else None,
            "customers": out.get("customers"),
            "recommendations": [d.model_dump() for d in out["recommendations"]],
            "sources": [s.model_dump() for s in out.get("sources", [])],
            "research_note": out.get("research_note", "")}
        run.result = json.loads(json.dumps(
            result, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
        run.tokens, run.status = out.get("tokens", 0), "done"
        run.steps = [AgentStep(**step) for step in out["trace"]]
    except DataError as e:
        run.status, run.error = "failed", str(e)[:500]
        run.steps = [AgentStep(**step) for step in getattr(e, "trace", [])]
    except AgentTimeout as e:
        run.status, run.error = "failed", str(e)[:500]
        run.steps = [AgentStep(**step) for step in getattr(e, "trace", [])]
    except Exception as e:
        run.steps = [AgentStep(**step) for step in getattr(e, "trace", [])]
        log.exception("Run %s failed", run.id)
        run.status, run.error = "failed", type(e).__name__
    db.commit()
    return show(run)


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
                       "approved": "Approved by the account owner.",
                       "rejected": "Rejected by the account owner. Do not act on the "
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
def list_runs(user=Depends(current_user), db=Depends(get_db)):
    recover_interrupted(db)
    query = select(Run).where(Run.user_id == user.id).order_by(Run.id.desc()).limit(50)
    return [show(r, full=False) for r in db.scalars(query)]


@router.get("/metrics")
def metrics(user=Depends(current_user), db=Depends(get_db)):
    """Totals for the signed-in user's runs."""
    mine = Run.user_id == user.id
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
    if not run or run.user_id != user.id:
        raise HTTPException(404, "Run not found")
    return show(run)


class Decision(BaseModel):
    decision: Literal["approved", "rejected"]
    comment: str = Field("", max_length=500)


@router.post("/runs/{run_id}/decision")
def decide(run_id: int, body: Decision, user=Depends(current_user), db=Depends(get_db)):
    run = db.get(Run, run_id)
    if not run or run.user_id != user.id:
        raise HTTPException(404, "Run not found")
    if decision_of(run) == "not_required":
        raise HTTPException(409, "This run has no approved recommendations to decide on")
    # conditional update: of two simultaneous decisions only one can win
    changed = db.execute(update(Run).where(Run.id == run.id, Run.decision == "").values(
        decision=body.decision, decision_comment=body.comment, decided_at=now())
        .execution_options(synchronize_session=False))
    db.commit()
    if not changed.rowcount:
        raise HTTPException(409, "A decision was already recorded")
    db.refresh(run)
    log.info("decision run=%s user=%s %s", run.id, user.id, body.decision)
    return show(run)


app.include_router(router, prefix="/v1")
app.include_router(router, include_in_schema=False)  # unversioned paths, kept for old clients
