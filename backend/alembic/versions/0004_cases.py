"""cases, investigator decisions, audit log"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    op.create_table("cases",
        sa.Column("case_id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("customer_id", sa.Text, nullable=False),
        sa.Column("status", sa.Text, nullable=False, server_default="open"),
        sa.Column("priority", sa.Float, nullable=False), sa.Column("max_risk", sa.Float, nullable=False),
        sa.Column("n_alerts", sa.Integer, nullable=False), sa.Column("total_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("first_alert_ts", sa.DateTime, nullable=False), sa.Column("last_alert_ts", sa.DateTime, nullable=False),
        sa.Column("top_reasons", JSONB, nullable=False, server_default="[]"),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.clock_timestamp()),
        sa.Column("updated_at", sa.DateTime, nullable=False, server_default=sa.func.clock_timestamp()),
        sa.Column("decided_at", sa.DateTime), sa.Column("decided_by", sa.Integer, sa.ForeignKey("users.user_id")),
        sa.CheckConstraint("status in ('open','escalated','confirmed','dismissed')", name="ck_case_status"))
    op.create_index("ix_cases_status_priority", "cases", ["status", sa.text("priority desc")])
    op.create_index("ix_cases_customer", "cases", ["customer_id"])
    op.create_table("case_alerts",  # one alert belongs to exactly one case
        sa.Column("txn_id", sa.Text, primary_key=True),
        sa.Column("case_id", sa.Integer, sa.ForeignKey("cases.case_id", ondelete="CASCADE"), nullable=False))
    op.create_index("ix_case_alerts_case", "case_alerts", ["case_id"])
    op.create_table("case_decisions",  # the labels the models will learn from (Phase 6)
        sa.Column("decision_id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("case_id", sa.Integer, sa.ForeignKey("cases.case_id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.user_id"), nullable=False),
        sa.Column("decision", sa.Text, nullable=False), sa.Column("note", sa.Text, nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.clock_timestamp()),
        sa.CheckConstraint("decision in ('confirm','dismiss','escalate')", name="ck_decision"))
    op.create_index("ix_decisions_case", "case_decisions", ["case_id", "created_at"])
    op.create_table("audit_log",
        sa.Column("audit_id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("ts", sa.DateTime, nullable=False, server_default=sa.func.clock_timestamp()),
        sa.Column("user_id", sa.Integer), sa.Column("action", sa.Text, nullable=False),
        sa.Column("object_type", sa.Text), sa.Column("object_id", sa.Text), sa.Column("details", JSONB))
    op.create_index("ix_audit_ts", "audit_log", ["ts"])


def downgrade() -> None:
    for t in ("audit_log", "case_decisions", "case_alerts", "cases"):
        op.drop_table(t)
