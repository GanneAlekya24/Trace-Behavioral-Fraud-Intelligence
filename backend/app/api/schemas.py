"""Shapes of API responses. FastAPI turns these into the docs page at /docs."""
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel


class Reason(BaseModel):
    code: str
    text: str
    source: Literal["network", "model", "pattern"]
    feature: str
    value: float
    impact: float


class RuleOut(BaseModel):
    rule_id: str
    name: str
    description: str
    severity: int


class ScoreOut(BaseModel):
    risk_score: float
    band: Literal["low", "medium", "high", "critical"]
    behavior_score: float
    graph_score: float
    model_score: float
    is_alert: bool
    model_version: str
    reasons: list[Reason]


class TransactionOut(BaseModel):
    txn_id: str
    ts: datetime
    customer_id: str
    account_id: str
    channel: str
    amount: float
    merchant_id: str | None
    merchant_category: str | None
    recipient_account: str | None
    device_id: str | None
    ip_address: str | None
    city: str | None
    country: str | None
    status: str
    score: ScoreOut | None
    rule_hits: list[str]


class TransactionPage(BaseModel):
    total: int
    limit: int
    offset: int
    items: list[TransactionOut]


class CustomerOut(BaseModel):
    customer_id: str
    name: str
    age: int
    segment: str
    city: str
    state: str
    monthly_income: int | None  # hidden from analysts
    phone: str | None           # masked for analysts
    pii_masked: bool = False
    account_id: str
    account_type: str
    account_opened: datetime
    credit_limit: int
    alerts: int
    highest_risk: float | None
    profile: dict[str, Any] | None


class EntityRiskOut(BaseModel):
    entity_type: str
    entity_id: str
    confirmed_fraud: bool
    hops_to_fraud: int | None  # null = no link to confirmed fraud within two steps
    linked_accounts: int
    pagerank: float
    fraud_rank: float
    community_id: int | None
    community_accounts: int
    community_confirmed: int


class SummaryOut(BaseModel):
    data_until: datetime | None
    transactions: int
    alerts: int
    alerts_last_7_days: int
    critical_alerts: int
    rule_alerts: int
    confirmed_frauds: int
    model_version: str | None
