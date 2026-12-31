"""Closing interrupted runs and deleting data."""
import logging
from datetime import timedelta

from sqlalchemy import delete, func, select, update

from app.core import config
from app.db.models import (
    AgentStep,
    AuditLog,
    Dataset,
    RecommendationRecord,
    ResearchSource,
    Run,
    now,
)

log = logging.getLogger("ops")
ACTIVE = ("queued", "running")


def recover_interrupted(db):
    """A run whose process died would otherwise show as running for ever."""
    cutoff = now() - timedelta(seconds=config.STALE_RUN_SECONDS)
    db.execute(update(Run)
               .where(Run.status == "running",
                      func.coalesce(Run.started_at, Run.created_at) < cutoff)
               .values(status="failed", error="Interrupted before it finished; run it again")
               .execution_options(synchronize_session=False))
    db.commit()


def delete_dataset(db, dataset_id: int) -> bool:
    """Removes a file and everything derived from it, in the caller's transaction.
    False if an analysis of it is still queued or running. Lock the dataset row first."""
    runs = select(Run.id).where(Run.dataset_id == dataset_id)
    if db.scalar(runs.where(Run.status.in_(ACTIVE)).limit(1)):
        return False
    for model in (RecommendationRecord, ResearchSource, AgentStep):
        db.execute(delete(model).where(model.run_id.in_(runs))
                   .execution_options(synchronize_session=False))
    db.execute(delete(Run).where(Run.dataset_id == dataset_id)
               .execution_options(synchronize_session=False))
    db.execute(delete(Dataset).where(Dataset.id == dataset_id)
               .execution_options(synchronize_session=False))
    return True


def purge_expired(db) -> int:
    """Deletes uploads older than DATA_RETENTION_DAYS. Off unless that is set."""
    days = config.retention_days()
    if not days:
        return 0
    cutoff = now() - timedelta(days=days)
    old = db.execute(select(Dataset.id, Dataset.org_id, Dataset.user_id)
                     .where(Dataset.created_at < cutoff)).all()
    removed = 0
    for dataset_id, org_id, user_id in old:
        db.execute(select(Dataset.id).where(Dataset.id == dataset_id).with_for_update())
        if delete_dataset(db, dataset_id):
            db.add(AuditLog(org_id=org_id, user_id=user_id, action="dataset.expired",
                            target=str(dataset_id)))
            removed += 1
        db.commit()
    if removed:
        log.info("retention removed %s datasets", removed)
    return removed
