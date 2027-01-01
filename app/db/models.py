from datetime import datetime, timezone

from sqlalchemy import DateTime, ForeignKey, LargeBinary, String, UniqueConstraint, true
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from app.services.crypto import SealedJSON, SealedText


def now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    type_annotation_map = {datetime: DateTime(timezone=True)}


class Organisation(Base):
    __tablename__ = "organisations"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(default=now)


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    org_id: Mapped[int] = mapped_column(ForeignKey("organisations.id"), index=True)
    role: Mapped[str] = mapped_column(String(10), default="admin", server_default="admin")
    active: Mapped[bool] = mapped_column(default=True, server_default=true())
    token_version: Mapped[int] = mapped_column(default=0, server_default="0")


class Dataset(Base):
    __tablename__ = "datasets"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organisations.id"), index=True)
    filename: Mapped[str] = mapped_column(String(200))
    content: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    created_at: Mapped[datetime] = mapped_column(default=now)


class Run(Base):
    __tablename__ = "runs"
    __table_args__ = (UniqueConstraint("user_id", "idempotency_key", name="uq_runs_user_key"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organisations.id"), index=True)
    dataset_id: Mapped[int] = mapped_column(ForeignKey("datasets.id"), index=True)
    question: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20), default="running", index=True)
    request: Mapped[dict | None] = mapped_column(SealedJSON)
    started_at: Mapped[datetime | None]
    error: Mapped[str] = mapped_column(String(500), default="")
    result: Mapped[dict | None] = mapped_column(SealedJSON)
    tokens: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(default=now)
    idempotency_key: Mapped[str | None] = mapped_column(String(100))
    request_hash: Mapped[str] = mapped_column(String(64), default="", server_default="")
    decision: Mapped[str] = mapped_column(String(10), default="", server_default="")
    decision_comment: Mapped[str] = mapped_column(String(500), default="", server_default="")
    decided_at: Mapped[datetime | None]
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    steps: Mapped[list["AgentStep"]] = relationship(order_by="AgentStep.id")


class AgentStep(Base):
    __tablename__ = "agent_steps"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"), index=True)
    agent: Mapped[str] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20))
    seconds: Mapped[float]
    error: Mapped[str] = mapped_column(String(100), default="")
    tokens: Mapped[int] = mapped_column(default=0, server_default="0")
    detail: Mapped[str] = mapped_column(SealedText, default="", server_default="")


class Owned:
    """Rows that belong to one organisation."""
    id: Mapped[int] = mapped_column(primary_key=True)
    org_id: Mapped[int] = mapped_column(ForeignKey("organisations.id"), index=True)


class AuditLog(Owned, Base):
    __tablename__ = "audit_logs"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(30))
    target: Mapped[str] = mapped_column(String(100), default="")
    created_at: Mapped[datetime] = mapped_column(default=now)


class ResearchSource(Owned, Base):
    __tablename__ = "research_sources"
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"), index=True)
    fact_id: Mapped[str] = mapped_column(String(20))
    url: Mapped[str] = mapped_column(SealedText)
    title: Mapped[str] = mapped_column(SealedText)
    domain: Mapped[str] = mapped_column(SealedText)
    published: Mapped[str | None] = mapped_column(String(10))
    retrieved: Mapped[str] = mapped_column(String(10))
    relevance: Mapped[str] = mapped_column(SealedText)
    score: Mapped[float | None]


class RecommendationRecord(Owned, Base):
    __tablename__ = "recommendations"
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"), index=True)
    position: Mapped[int]
    priority: Mapped[str] = mapped_column(String(10))
    confidence: Mapped[str] = mapped_column(String(10))
    detail: Mapped[dict] = mapped_column(SealedJSON)


class RateEvent(Base):
    """One counted attempt, shared by every API process."""
    __tablename__ = "rate_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(80), index=True)
    at: Mapped[float]
