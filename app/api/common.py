"""Shared by the API modules: rate limit, audit trail and paging."""
import time
from collections import defaultdict

from fastapi import HTTPException, Query, Request, Response
from sqlalchemy import func, select

from app.db.models import AuditLog, User

attempts: dict[str, list[float]] = defaultdict(list)  # per process only


def throttle(key: str):
    """At most 10 calls a minute for one key."""
    cutoff = time.time() - 60
    if len(attempts) > 1000:  # forget callers who have gone quiet
        for old in [k for k, seen in attempts.items() if not seen or seen[-1] <= cutoff]:
            del attempts[old]
    attempts[key] = [t for t in attempts[key] if t > cutoff]
    if len(attempts[key]) >= 10:
        raise HTTPException(429, "Too many attempts; wait a minute")
    attempts[key].append(time.time())


def limit(request: Request):
    throttle(f"ip:{request.client.host if request.client else 'unknown'}")


def audit(db, user: User, action: str, target: object = ""):
    """Added to the caller's transaction. Never pass passwords or file contents."""
    db.add(AuditLog(org_id=user.org_id, user_id=user.id, action=action,
                    target=str(target)[:100]))


class Page:
    def __init__(self, response: Response, limit: int = Query(50, ge=1, le=100),
                 offset: int = Query(0, ge=0)):
        self.response, self.limit, self.offset = response, limit, offset

    def rows(self, db, query):
        total = db.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
        self.response.headers["X-Total-Count"] = str(total)
        return db.scalars(query.limit(self.limit).offset(self.offset)).all()
