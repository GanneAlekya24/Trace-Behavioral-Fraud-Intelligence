"""core schema: reference data, transactions, evaluation truth

Ground truth lives in its own `truth` schema so detection code never reads it by accident.
"""
import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None


def upgrade() -> None:
    op.create_table("customers",
        sa.Column("customer_id", sa.Text, primary_key=True), sa.Column("name", sa.Text), sa.Column("age", sa.Integer),
        sa.Column("segment", sa.Text), sa.Column("city", sa.Text), sa.Column("state", sa.Text),
        sa.Column("monthly_income", sa.Integer), sa.Column("phone", sa.Text))
    op.create_table("accounts",
        sa.Column("account_id", sa.Text, primary_key=True),
        sa.Column("customer_id", sa.Text, sa.ForeignKey("customers.customer_id"), nullable=False),
        sa.Column("account_type", sa.Text), sa.Column("account_opened", sa.Date), sa.Column("credit_limit", sa.Integer))
    op.create_table("devices",
        sa.Column("device_id", sa.Text, primary_key=True), sa.Column("customer_id", sa.Text),
        sa.Column("os", sa.Text), sa.Column("model", sa.Text))
    op.create_table("merchants",
        sa.Column("merchant_id", sa.Text, primary_key=True), sa.Column("category", sa.Text), sa.Column("city", sa.Text))
    op.create_table("transactions",
        sa.Column("txn_id", sa.Text, primary_key=True), sa.Column("ts", sa.DateTime, nullable=False),
        sa.Column("customer_id", sa.Text, nullable=False), sa.Column("account_id", sa.Text, nullable=False),
        sa.Column("channel", sa.Text, nullable=False), sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("currency", sa.Text, nullable=False, server_default="INR"),
        sa.Column("merchant_id", sa.Text), sa.Column("merchant_category", sa.Text), sa.Column("recipient_account", sa.Text),
        sa.Column("device_id", sa.Text), sa.Column("ip_address", sa.Text), sa.Column("city", sa.Text),
        sa.Column("country", sa.Text), sa.Column("status", sa.Text, nullable=False),
        sa.Column("ingested_at", sa.DateTime, server_default=sa.func.now()),
        sa.CheckConstraint("amount > 0", name="ck_amount_positive"),
        sa.CheckConstraint("channel in ('UPI','CARD','NEFT','INTL')", name="ck_channel"))
    # Indexes follow the questions detection asks: "this customer's recent history", "who shares this device/IP/recipient"
    op.create_index("ix_txn_customer_ts", "transactions", ["customer_id", "ts"])
    op.create_index("ix_txn_ts", "transactions", ["ts"])
    for col in ("device_id", "ip_address", "recipient_account", "merchant_id"):
        op.create_index(f"ix_txn_{col}", "transactions", [col])
    op.execute("CREATE SCHEMA IF NOT EXISTS truth")
    op.create_table("txn_labels",
        sa.Column("txn_id", sa.Text, primary_key=True), sa.Column("is_fraud", sa.Boolean, nullable=False),
        sa.Column("scenario", sa.Text), sa.Column("campaign_id", sa.Text), schema="truth")
    op.create_table("fraud_entities",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True), sa.Column("entity_type", sa.Text),
        sa.Column("entity_id", sa.Text), sa.Column("scenario", sa.Text), sa.Column("campaign_id", sa.Text),
        sa.Column("role", sa.Text), sa.Column("first_fraud_ts", sa.DateTime), schema="truth")


def downgrade() -> None:
    op.drop_table("fraud_entities", schema="truth")
    op.drop_table("txn_labels", schema="truth")
    op.execute("DROP SCHEMA IF EXISTS truth")
    for t in ("transactions", "merchants", "devices", "accounts", "customers"):
        op.drop_table(t)
