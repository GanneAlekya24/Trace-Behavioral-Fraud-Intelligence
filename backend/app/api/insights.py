"""Endpoints for the Live feed, Customers and Activity log pages. All read-only."""
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import text

from .deps import Conn, at_least, viewer
from .detection import _SELECT, _txn
from .schemas import TransactionOut

router = APIRouter(prefix="/api", tags=["insights"], dependencies=[Depends(viewer)])


class FeedItem(TransactionOut):
    customer_name: str | None


@router.get("/feed", response_model=list[FeedItem])
def feed(c: Conn, limit: Annotated[int, Query(ge=1, le=100)] = 30) -> list[dict]:
    """The most recently scored payments, alerts or not, newest first."""
    # Pick the newest scores first, then join: joining all 300k+ rows before sorting takes seconds.
    rows = c.execute(text(f"""{_SELECT}, cu.name as customer_name
        from (select * from txn_scores order by ts desc, txn_id desc limit :limit) s join transactions t using (txn_id)
        left join customers cu on cu.customer_id = t.customer_id order by s.ts desc, t.txn_id desc"""), {"limit": limit}).mappings()
    return [{**_txn(r).model_dump(), "customer_name": r["customer_name"]} for r in rows]


class CustomerRow(BaseModel):
    customer_id: str
    name: str
    age: int
    segment: str
    city: str
    alerts: int
    highest_risk: float | None
    open_cases: int


class CustomerPage(BaseModel):
    total: int
    items: list[CustomerRow]


@router.get("/customers", response_model=CustomerPage)
def customers(c: Conn, q: Annotated[str, Query(max_length=80)] = "", sort: Literal["risk", "name"] = "risk",
              only_alerted: bool = False, limit: Annotated[int, Query(ge=1, le=200)] = 50, offset: Annotated[int, Query(ge=0)] = 0) -> dict:
    """Find customers by name, id or city. Riskiest first by default."""
    where, q = "true", q.strip()
    if q:  # position() looks for the plain text, so % and _ have no special meaning
        where += " and position(lower(:q) in lower(cu.name || ' | ' || cu.customer_id || ' | ' || coalesce(cu.city, ''))) > 0"
    if only_alerted:
        where += " and coalesce(r.alerts, 0) > 0"
    base = f"""from customers cu left join (select customer_id, max(risk_score) as highest_risk, count(*) filter (where is_alert) as alerts
        from txn_scores group by customer_id) r using (customer_id) where {where}"""
    order = "r.highest_risk desc nulls last, cu.customer_id" if sort == "risk" else "cu.name, cu.customer_id"
    p = dict(q=q, limit=limit, offset=offset)
    total = c.execute(text(f"select count(*) {base}"), p).scalar_one()
    rows = c.execute(text(f"""select cu.customer_id, cu.name, cu.age, cu.segment, cu.city, coalesce(r.alerts, 0) as alerts, r.highest_risk,
        (select count(*) from cases k where k.customer_id = cu.customer_id and k.status in ('open', 'escalated')) as open_cases
        {base} order by {order} limit :limit offset :offset"""), p).mappings().all()
    return dict(total=total, items=[dict(r) for r in rows])


class AuditRow(BaseModel):
    audit_id: int
    ts: datetime
    who: str | None
    role: str | None
    action: str
    object_type: str | None
    object_id: str | None
    details: dict[str, Any]


class AuditPage(BaseModel):
    total: int
    items: list[AuditRow]


@router.get("/audit", response_model=AuditPage, dependencies=[Depends(at_least("admin"))])
def audit(c: Conn, action: Annotated[str, Query(max_length=40)] = "", limit: Annotated[int, Query(ge=1, le=200)] = 50,
          offset: Annotated[int, Query(ge=0)] = 0) -> dict:
    """Who did what and when, newest first. Admins only. Large snapshots kept for undoing demos are left out."""
    where = "position(:a in l.action) = 1" if action else "true"
    p = dict(a=action, limit=limit, offset=offset)
    total = c.execute(text(f"select count(*) from audit_log l where {where}"), p).scalar_one()
    rows = c.execute(text(f"""select l.audit_id, l.ts, u.name as who, u.role, l.action, l.object_type, l.object_id, l.details
        from audit_log l left join users u using (user_id) where {where} order by l.ts desc, l.audit_id desc limit :limit offset :offset"""), p).mappings()
    items = []
    for r in rows:
        details = {k: v for k, v in (r["details"] or {}).items() if not k.startswith("profile") and not isinstance(v, (dict, list))}
        items.append({**r, "details": details})
    return dict(total=total, items=items)
