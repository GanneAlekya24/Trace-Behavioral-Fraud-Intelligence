"""detection: confirmed fraud, scores, rule hits, customer profiles, entity risk"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.create_table("fraud_confirmations",
        sa.Column("txn_id", sa.Text, primary_key=True), sa.Column("confirmed_at", sa.DateTime, nullable=False),
        sa.Column("source", sa.Text, nullable=False), sa.Column("recorded_at", sa.DateTime, server_default=sa.func.clock_timestamp()))
    op.create_index("ix_confirm_recorded", "fraud_confirmations", ["recorded_at"])
    op.create_table("txn_scores",
        sa.Column("txn_id", sa.Text, primary_key=True), sa.Column("customer_id", sa.Text, nullable=False),
        sa.Column("ts", sa.DateTime, nullable=False), sa.Column("risk_score", sa.Float, nullable=False),
        sa.Column("behavior_score", sa.Float, nullable=False), sa.Column("graph_score", sa.Float, nullable=False),
        sa.Column("model_score", sa.Float, nullable=False), sa.Column("is_alert", sa.Boolean, nullable=False),
        sa.Column("model_version", sa.Text, nullable=False), sa.Column("reasons", JSONB), sa.Column("features", JSONB),
        sa.Column("scored_at", sa.DateTime, server_default=sa.func.now()),
        sa.CheckConstraint("risk_score between 0 and 100", name="ck_risk_range"))
    op.create_index("ix_scores_alert_ts", "txn_scores", ["ts"], postgresql_where=sa.text("is_alert"))
    op.create_index("ix_scores_customer_ts", "txn_scores", ["customer_id", "ts"])
    op.create_table("rule_hits",
        sa.Column("txn_id", sa.Text, primary_key=True), sa.Column("rule_id", sa.Text, primary_key=True))
    op.create_index("ix_rule_hits_rule", "rule_hits", ["rule_id"])
    op.create_table("customer_profiles",
        sa.Column("customer_id", sa.Text, primary_key=True), sa.Column("profile", JSONB, nullable=False),
        sa.Column("updated_at", sa.DateTime, server_default=sa.func.now()))
    op.create_table("entity_risk",
        sa.Column("entity_type", sa.Text, primary_key=True), sa.Column("entity_id", sa.Text, primary_key=True),
        sa.Column("confirmed_fraud", sa.Boolean, nullable=False), sa.Column("hops_to_fraud", sa.Integer),
        sa.Column("linked_accounts", sa.Integer), sa.Column("pagerank", sa.Float), sa.Column("fraud_rank", sa.Float),
        sa.Column("community_id", sa.Integer))
    op.create_index("ix_entity_community", "entity_risk", ["community_id"])


def downgrade() -> None:
    for t in ("entity_risk", "customer_profiles", "rule_hits", "txn_scores", "fraud_confirmations"):
        op.drop_table(t)
