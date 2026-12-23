"""Read-only detection endpoints. Scores are produced by the batch job and the live scorer, never by a web request."""
import json
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import text

from ..detection.features import NO_PATH
from ..detection.rules import RULES
from ..detection.scoring import risk_band
from ..detection.store import current_dir
from .deps import Conn, viewer
from .privacy import mask_income, mask_phone, sees_pii
from .schemas import CustomerOut, EntityRiskOut, RuleOut, SummaryOut, TransactionOut, TransactionPage

router = APIRouter(prefix="/api", tags=["detection"], dependencies=[Depends(viewer)])


Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]

_SELECT = """select t.*, s.risk_score, s.behavior_score, s.graph_score, s.model_score, s.is_alert, s.model_version, s.reasons,
    coalesce((select array_agg(h.rule_id order by h.rule_id) from rule_hits h where h.txn_id = t.txn_id), '{}') as rule_hits"""


def _txn(r: Any) -> TransactionOut:
    d = dict(r)
    score = None
    if d["risk_score"] is not None:
        score = dict({k: d[k] for k in ("risk_score", "behavior_score", "graph_score", "model_score", "is_alert", "model_version")},
                     band=risk_band(d["risk_score"]), reasons=d["reasons"] or [])
    return TransactionOut(**{k: d[k] for k in TransactionOut.model_fields if k not in ("score",)}, score=score)


@router.get("/summary", response_model=SummaryOut)
def summary(c: Conn) -> dict:
    row = c.execute(text("""
        with now_ as (select max(ts) as t from transactions)
        select (select t from now_) as data_until, (select count(*) from transactions) as transactions,
          (select count(*) from txn_scores where is_alert) as alerts,
          (select count(*) from txn_scores where is_alert and ts > (select t from now_) - interval '7 days') as alerts_last_7_days,
          (select count(*) from txn_scores where is_alert and risk_score >= 85) as critical_alerts,
          (select count(distinct txn_id) from rule_hits) as rule_alerts,
          (select count(*) from fraud_confirmations where confirmed_at <= (select t from now_)) as confirmed_frauds""")).mappings().one()
    d = current_dir()
    return {**row, "model_version": d.name if d else None}


@router.get("/alerts", response_model=TransactionPage)
def alerts(c: Conn, min_score: Annotated[float, Query(ge=0, le=100)] = 60, since: datetime | None = None,
           until: datetime | None = None, sort: Literal["risk", "newest"] = "risk", limit: Limit = 50, offset: Offset = 0) -> dict:
    """TRACE alerts, riskiest first by default."""
    where = "s.is_alert and s.risk_score >= :m"
    p: dict[str, Any] = dict(m=min_score, limit=limit, offset=offset)
    if since:
        where, p["since"] = where + " and s.ts >= :since", since
    if until:
        where, p["until"] = where + " and s.ts < :until", until
    order = "s.risk_score desc, s.ts desc, s.txn_id" if sort == "risk" else "s.ts desc, s.txn_id"
    total = c.execute(text(f"select count(*) from txn_scores s where {where}"), p).scalar_one()
    rows = c.execute(text(f"{_SELECT} from txn_scores s join transactions t using (txn_id) where {where} order by {order} limit :limit offset :offset"), p)
    return dict(total=total, limit=limit, offset=offset, items=[_txn(r) for r in rows.mappings()])


@router.get("/transactions/{txn_id}", response_model=TransactionOut)
def transaction(txn_id: str, c: Conn) -> TransactionOut:
    r = c.execute(text(f"{_SELECT} from transactions t left join txn_scores s using (txn_id) where t.txn_id = :i"), {"i": txn_id}).mappings().first()
    if r is None:
        raise HTTPException(404, "Transaction not found")
    return _txn(r)


@router.get("/customers/{customer_id}", response_model=CustomerOut)
def customer(customer_id: str, c: Conn) -> dict:
    """Customer details with their learned normal behaviour."""
    r = c.execute(text("""select c.*, a.account_id, a.account_type, a.account_opened, a.credit_limit, p.profile,
        (select count(*) from txn_scores s where s.customer_id = c.customer_id and s.is_alert) as alerts,
        (select max(risk_score) from txn_scores s where s.customer_id = c.customer_id) as highest_risk
        from customers c join accounts a using (customer_id) left join customer_profiles p using (customer_id)
        where c.customer_id = :i order by a.account_id limit 1"""), {"i": customer_id}).mappings().first()
    if r is None:
        raise HTTPException(404, "Customer not found")
    return {**r, "phone": mask_phone(r["phone"]), "monthly_income": mask_income(r["monthly_income"]),
            "pii_masked": not sees_pii()}


@router.get("/customers/{customer_id}/transactions", response_model=TransactionPage)
def customer_transactions(customer_id: str, c: Conn, limit: Limit = 50, offset: Offset = 0) -> dict:
    p = dict(i=customer_id, limit=limit, offset=offset)
    if not c.execute(text("select 1 from customers where customer_id = :i"), p).first():
        raise HTTPException(404, "Customer not found")
    total = c.execute(text("select count(*) from transactions where customer_id = :i"), p).scalar_one()
    rows = c.execute(text(f"{_SELECT} from transactions t left join txn_scores s using (txn_id) where t.customer_id = :i order by t.ts desc, t.txn_id limit :limit offset :offset"), p)
    return dict(total=total, limit=limit, offset=offset, items=[_txn(r) for r in rows.mappings()])


@router.get("/entities/{entity_type}/{entity_id}", response_model=EntityRiskOut)
def entity(entity_type: Literal["account", "device", "ip"], entity_id: str, c: Conn) -> dict:
    """Network risk of an account, device or IP address, as of the last batch run."""
    r = c.execute(text("""select e.*,
        (select count(*) from entity_risk x where x.community_id = e.community_id and x.entity_type = 'account') as community_accounts,
        (select count(*) from entity_risk x where x.community_id = e.community_id and x.confirmed_fraud) as community_confirmed
        from entity_risk e where e.entity_type = :t and e.entity_id = :i"""), {"t": entity_type, "i": entity_id}).mappings().first()
    if r is None:
        raise HTTPException(404, "Entity not found")
    return {**r, "hops_to_fraud": r["hops_to_fraud"] if r["hops_to_fraud"] < NO_PATH else None}


@router.get("/rules", response_model=list[RuleOut])
def rules() -> list[dict]:
    return [dict(rule_id=r.rule_id, name=r.name, description=r.description, severity=r.severity) for r in RULES]


def _model_file(name: str) -> dict[str, Any]:
    d = current_dir()
    if d is None:
        raise HTTPException(503, "No trained model yet")
    return json.loads((d / name).read_text(encoding="utf-8"))


@router.get("/evaluation")
def evaluation() -> dict[str, Any]:
    """TRACE vs legacy rules on the unseen test period."""
    return _model_file("evaluation.json")


@router.get("/model")
def model() -> dict[str, Any]:
    return _model_file("metadata.json")
