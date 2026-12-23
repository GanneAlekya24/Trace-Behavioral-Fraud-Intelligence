"""emerging patterns, admin settings, training runs, fraud rings on cases"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    op.create_table("patterns",  # groups of suspicious payments that no known fraud type explains
        sa.Column("pattern_id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("status", sa.Text, nullable=False, server_default="pending"),
        sa.Column("title", sa.Text, nullable=False), sa.Column("description", sa.Text, nullable=False),
        sa.Column("facts", JSONB, nullable=False),      # what the payments have in common, for the card
        sa.Column("signature", JSONB, nullable=False),  # how to recognise new payments like these, once approved
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.clock_timestamp()),
        sa.Column("decided_at", sa.DateTime), sa.Column("decided_by", sa.Integer, sa.ForeignKey("users.user_id")),
        sa.Column("note", sa.Text, nullable=False, server_default=""),
        sa.CheckConstraint("status in ('pending','approved','rejected')", name="ck_pattern_status"))
    op.create_table("pattern_members",
        sa.Column("pattern_id", sa.Integer, sa.ForeignKey("patterns.pattern_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("txn_id", sa.Text, primary_key=True))
    op.create_table("app_settings",  # small admin choices, e.g. the alert threshold
        sa.Column("key", sa.Text, primary_key=True), sa.Column("value", JSONB, nullable=False),
        sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.clock_timestamp()),
        sa.Column("updated_by", sa.Integer, sa.ForeignKey("users.user_id")))
    op.create_table("training_runs",
        sa.Column("run_id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("status", sa.Text, nullable=False, server_default="queued"),
        sa.Column("reason", sa.Text, nullable=False),  # 'button' or 'schedule'
        sa.Column("requested_by", sa.Integer, sa.ForeignKey("users.user_id")),
        sa.Column("requested_at", sa.DateTime, nullable=False, server_default=sa.func.clock_timestamp()),
        sa.Column("started_at", sa.DateTime), sa.Column("finished_at", sa.DateTime),
        sa.Column("version", sa.Text), sa.Column("message", sa.Text, nullable=False, server_default=""),
        sa.CheckConstraint("status in ('queued','running','done','failed')", name="ck_run_status"))
    op.add_column("cases", sa.Column("ring_id", sa.Integer))   # cases linked by a shared device, IP or payee
    op.add_column("cases", sa.Column("ring_size", sa.Integer, nullable=False, server_default="1"))
    op.create_index("ix_cases_ring", "cases", ["ring_id"])


def downgrade() -> None:
    op.drop_index("ix_cases_ring", "cases")
    op.drop_column("cases", "ring_size")
    op.drop_column("cases", "ring_id")
    for t in ("training_runs", "app_settings", "pattern_members", "patterns"):
        op.drop_table(t)
