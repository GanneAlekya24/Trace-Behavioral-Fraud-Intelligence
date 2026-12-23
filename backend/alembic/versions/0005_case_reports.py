"""AI investigation reports"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    op.create_table("case_reports",  # the latest report for each case
        sa.Column("case_id", sa.Integer, sa.ForeignKey("cases.case_id", ondelete="CASCADE"), primary_key=True),
        sa.Column("report", JSONB, nullable=False), sa.Column("model", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.clock_timestamp()))


def downgrade() -> None:
    op.drop_table("case_reports")
