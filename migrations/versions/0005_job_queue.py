"""runs can wait in a queue for a worker"""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("runs") as t:
        t.add_column(sa.Column("request", sa.JSON))
        t.add_column(sa.Column("started_at", sa.DateTime))
        t.create_index("ix_runs_status", ["status"])


def downgrade():
    with op.batch_alter_table("runs") as t:
        t.drop_index("ix_runs_status")
        t.drop_column("started_at")
        t.drop_column("request")
