"""shared rate limits, encrypted text columns, dataset index, timezone-aware times"""
import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

TIMES = {"organisations": ["created_at"], "datasets": ["created_at"],
         "runs": ["created_at", "started_at", "decided_at"], "audit_logs": ["created_at"]}
TEXTS = {"agent_steps": {"detail": 1000},
         "research_sources": {"url": 500, "title": 100, "domain": 253, "relevance": 200}}


def upgrade():
    op.create_table("rate_events", sa.Column("id", sa.Integer, primary_key=True),
                    sa.Column("key", sa.String(80), nullable=False),
                    sa.Column("at", sa.Float, nullable=False))
    op.create_index("ix_rate_events_key", "rate_events", ["key"])
    op.create_index("ix_runs_dataset_id", "runs", ["dataset_id"])
    for table, columns in TEXTS.items():
        with op.batch_alter_table(table) as t:
            for column, length in columns.items():
                t.alter_column(column, existing_type=sa.String(length), type_=sa.Text)
    if op.get_bind().dialect.name == "postgresql":  # SQLite has no timezone type
        for table, columns in TIMES.items():
            for column in columns:  # the stored values are UTC
                op.alter_column(table, column, type_=sa.DateTime(timezone=True),
                                postgresql_using=f"{column} AT TIME ZONE 'UTC'")


def downgrade():
    """Text columns stay as they are: shortening them could cut encrypted values."""
    if op.get_bind().dialect.name == "postgresql":
        for table, columns in TIMES.items():
            for column in columns:
                op.alter_column(table, column, type_=sa.DateTime,
                                postgresql_using=f"{column} AT TIME ZONE 'UTC'")
    op.drop_index("ix_runs_dataset_id", "runs")
    op.drop_table("rate_events")
