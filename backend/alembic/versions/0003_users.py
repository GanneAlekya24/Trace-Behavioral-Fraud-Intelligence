"""users: people who can sign in, with one role each"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    op.create_table("users",
        sa.Column("user_id", sa.Integer, sa.Identity(), primary_key=True),
        sa.Column("username", sa.Text, nullable=False, unique=True),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("role", sa.Text, nullable=False),
        sa.Column("password_hash", sa.Text, nullable=False),
        sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("role in ('analyst', 'senior_investigator', 'admin')", name="ck_user_role"),
        sa.CheckConstraint("username = lower(username)", name="ck_username_lower"))


def downgrade() -> None:
    op.drop_table("users")
