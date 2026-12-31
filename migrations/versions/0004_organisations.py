"""organisations, roles, audit log, stored sources and recommendations"""
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def child(name: str, *columns):
    op.create_table(
        name, sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("org_id", sa.Integer, sa.ForeignKey("organisations.id"), nullable=False),
        *columns)
    op.create_index(f"ix_{name}_org_id", name, ["org_id"])


def upgrade():
    op.create_table(
        "organisations", sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(50), nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False))
    with op.batch_alter_table("users") as t:
        t.add_column(sa.Column("org_id", sa.Integer))
        t.add_column(sa.Column("role", sa.String(10), nullable=False, server_default="admin"))
        t.add_column(sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()))
        t.add_column(sa.Column("token_version", sa.Integer, nullable=False, server_default="0"))
    for name in ("datasets", "runs"):
        with op.batch_alter_table(name) as t:
            t.add_column(sa.Column("org_id", sa.Integer))
    with op.batch_alter_table("runs") as t:
        t.add_column(sa.Column("decided_by", sa.Integer))

    child("audit_logs",
          sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), nullable=False),
          sa.Column("action", sa.String(30), nullable=False),
          sa.Column("target", sa.String(100), nullable=False),
          sa.Column("created_at", sa.DateTime, nullable=False))
    run_id = lambda: sa.Column("run_id", sa.Integer, sa.ForeignKey("runs.id"),  # noqa: E731
                               nullable=False, index=True)
    child("research_sources", run_id(),
          sa.Column("fact_id", sa.String(20), nullable=False),
          sa.Column("url", sa.String(500), nullable=False),
          sa.Column("title", sa.String(100), nullable=False),
          sa.Column("domain", sa.String(253), nullable=False),
          sa.Column("published", sa.String(10)),
          sa.Column("retrieved", sa.String(10), nullable=False),
          sa.Column("relevance", sa.String(200), nullable=False),
          sa.Column("score", sa.Float))
    child("recommendations", run_id(),
          sa.Column("position", sa.Integer, nullable=False),
          sa.Column("priority", sa.String(10), nullable=False),
          sa.Column("confidence", sa.String(10), nullable=False),
          sa.Column("detail", sa.JSON, nullable=False))
    backfill()

    for name in ("users", "datasets", "runs"):
        with op.batch_alter_table(name) as t:
            t.alter_column("org_id", existing_type=sa.Integer, nullable=False)
            t.create_foreign_key(f"fk_{name}_org", "organisations", ["org_id"], ["id"])
            t.create_index(f"ix_{name}_org_id", ["org_id"])
    with op.batch_alter_table("runs") as t:
        t.create_foreign_key("fk_runs_decided_by", "users", ["decided_by"], ["id"])


def backfill():
    """Each existing account gets its own organisation and keeps its data."""
    db = op.get_bind()
    orgs = sa.table("organisations", sa.column("id", sa.Integer), sa.column("name"),
                    sa.column("created_at", sa.DateTime))
    users = sa.table("users", sa.column("id"), sa.column("username"), sa.column("org_id"))
    owned = [sa.table(n, sa.column("user_id"), sa.column("org_id")) for n in ("datasets", "runs")]
    created = datetime.now(timezone.utc).replace(tzinfo=None)
    for user_id, username in db.execute(sa.select(users.c.id, users.c.username)).all():
        org_id = db.execute(sa.insert(orgs).values(name=username, created_at=created)
                            .returning(orgs.c.id)).scalar_one()
        db.execute(sa.update(users).where(users.c.id == user_id).values(org_id=org_id))
        for table in owned:
            db.execute(sa.update(table).where(table.c.user_id == user_id).values(org_id=org_id))

    runs = sa.table("runs", sa.column("id"), sa.column("org_id"), sa.column("user_id"),
                    sa.column("result", sa.JSON), sa.column("decision"), sa.column("decided_by"))
    db.execute(sa.update(runs).where(runs.c.decision != "").values(decided_by=runs.c.user_id))
    source_keys = ("fact_id", "url", "title", "domain", "published", "retrieved",
                   "relevance", "score")
    sources = sa.table("research_sources", sa.column("run_id"), sa.column("org_id"),
                       *[sa.column(k) for k in source_keys])
    advice = sa.table("recommendations", sa.column("run_id"), sa.column("org_id"),
                      sa.column("position"), sa.column("priority"), sa.column("confidence"),
                      sa.column("detail", sa.JSON))
    for run in db.execute(sa.select(runs.c.id, runs.c.org_id, runs.c.result)).all():
        result = run.result or {}
        for s in result.get("sources", []):
            db.execute(sa.insert(sources).values(
                run_id=run.id, org_id=run.org_id, **{k: s.get(k) for k in source_keys}))
        for i, d in enumerate(result.get("recommendations", [])):
            db.execute(sa.insert(advice).values(
                run_id=run.id, org_id=run.org_id, position=i, priority=d["priority"],
                confidence=d["confidence"], detail=d))


def downgrade():
    for name in ("recommendations", "research_sources", "audit_logs"):
        op.drop_table(name)
    with op.batch_alter_table("runs") as t:
        t.drop_constraint("fk_runs_decided_by", type_="foreignkey")
        t.drop_column("decided_by")
    for name in ("users", "datasets", "runs"):
        with op.batch_alter_table(name) as t:
            t.drop_index(f"ix_{name}_org_id")
            t.drop_constraint(f"fk_{name}_org", type_="foreignkey")
            t.drop_column("org_id")
    with op.batch_alter_table("users") as t:
        for column in ("token_version", "active", "role"):
            t.drop_column(column)
    op.drop_table("organisations")
