"""duplicate protection and human decisions on runs"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("runs") as runs:
        runs.add_column(sa.Column("idempotency_key", sa.String(100)))
        runs.add_column(sa.Column("request_hash", sa.String(64), server_default="",
                                  nullable=False))
        runs.add_column(sa.Column("decision", sa.String(10), server_default="", nullable=False))
        runs.add_column(sa.Column("decision_comment", sa.String(500), server_default="",
                                  nullable=False))
        runs.add_column(sa.Column("decided_at", sa.DateTime))
        runs.create_unique_constraint("uq_runs_user_key", ["user_id", "idempotency_key"])


def downgrade():
    with op.batch_alter_table("runs") as runs:
        runs.drop_constraint("uq_runs_user_key", type_="unique")
        for name in ("decided_at", "decision_comment", "decision", "request_hash",
                     "idempotency_key"):
            runs.drop_column(name)
