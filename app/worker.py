"""Takes queued analyses from the database, one at a time. Start more processes for more."""
import logging
import signal
import time

from sqlalchemy import select, update

from app.core import config
from app.db.models import Run, now
from app.db.session import Session
from app.services.crypto import cipher
from app.services.execution import execute
from app.services.maintenance import purge_expired, recover_interrupted

log = logging.getLogger("worker")
POLL_SECONDS = 1.0
MAINTENANCE_SECONDS = 300


def claim(db) -> Run | None:
    """Marks the oldest queued run as ours. Two workers can never take the same one."""
    while True:
        run_id = db.scalar(select(Run.id).where(Run.status == "queued").order_by(Run.id)
                           .limit(1).with_for_update(skip_locked=True))
        if run_id is None:
            db.rollback()
            return None
        # the condition also protects databases without row locks
        taken = db.execute(update(Run).where(Run.id == run_id, Run.status == "queued")
                           .values(status="running", started_at=now())
                           .execution_options(synchronize_session=False))
        db.commit()
        if taken.rowcount:
            return db.get(Run, run_id, populate_existing=True)


def work_once(sessions=Session) -> bool:
    with sessions() as db:
        run = claim(db)
        if run is None:
            return False
        log.info("run %s started", run.id)
        execute(db, run)
        log.info("run %s %s", run.id, run.status)
        return True


def main():
    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s %(message)s")
    config.agent_timeout()
    config.retention_days()
    cipher()
    stopping: list[int] = []
    for name in (signal.SIGINT, signal.SIGTERM):  # finish the current run, then leave
        signal.signal(name, lambda number, frame: stopping.append(number))
    log.info("worker ready")
    last = float("-inf")
    while not stopping:
        try:
            if time.monotonic() - last > MAINTENANCE_SECONDS:
                with Session() as db:
                    recover_interrupted(db)
                    purge_expired(db)
                last = time.monotonic()
            if not work_once():
                time.sleep(POLL_SECONDS)
        except Exception:  # a lost database connection must not end the worker
            log.exception("worker error")
            time.sleep(5)
    log.info("worker stopped")


if __name__ == "__main__":
    main()
