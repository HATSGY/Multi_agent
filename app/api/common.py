"""Shared by the API modules: rate limit, audit trail and paging."""
import hashlib
import time

from fastapi import Depends, HTTPException, Query, Request, Response
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db.models import AuditLog, RateEvent, User
from app.db.session import get_db


def counted(db, key: str, window: int, *, add: bool, most: int) -> None:
    """Refuses a key that already has `most` events in the window; optionally adds one.
    Uses its own transaction, so the count stays even when the request is then refused."""
    with Session(db.get_bind()) as own:
        if own.get_bind().dialect.name == "postgresql":  # count and add as one step
            own.execute(select(func.pg_advisory_xact_lock(func.hashtext(key))))
        now = time.time()
        own.execute(delete(RateEvent).where(RateEvent.at < now - 3600))
        seen = own.scalars(select(func.count(RateEvent.id)).where(
            RateEvent.key == key, RateEvent.at > now - window)).one()
        if seen >= most:
            own.commit()
            raise HTTPException(429, "Too many attempts; wait a while and try again")
        if add:
            own.add(RateEvent(key=key, at=now))
        own.commit()


def throttle(db, key: str, most: int = 10, window: int = 60):
    counted(db, key, window, add=True, most=most)


def address(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def login_limit(request: Request, db=Depends(get_db)):
    throttle(db, f"login:{address(request)}", most=20)


def signup_limit(request: Request, db=Depends(get_db)):
    throttle(db, f"signup:{address(request)}")


def account_key(username: str) -> str:
    # hashed: people sometimes type a password into the username box
    return "fail:" + hashlib.sha256(username.casefold().encode()).hexdigest()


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
