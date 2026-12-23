"""Case queue, case detail and investigator decisions."""
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import text

from .. import audit
from ..auth.users import RANK, User
from ..cases.build import build_cases
from ..feedback.labels import record_confirmed_fraud
from .deps import Conn, CurrentUser, at_least, viewer
from .detection import _SELECT, _txn
from .schemas import TransactionOut

router = APIRouter(prefix="/api/cases", tags=["cases"], dependencies=[Depends(viewer)])
Status = Literal["open", "escalated", "confirmed", "dismissed"]


class CaseSummary(BaseModel):
    case_id: int
    customer_id: str
    customer_name: str | None
    city: str | None
    status: Status
    priority: float
    max_risk: float
    n_alerts: int
    total_amount: float
    first_alert_ts: datetime
    last_alert_ts: datetime
    created_at: datetime  # when the case was opened (real clock time), for "time waiting"
    top_reasons: list[str]
    ring_id: int | None = None  # set when the triage agent linked this case to other customers' cases
    ring_size: int = 1


class CasePage(BaseModel):
    total: int
    items: list[CaseSummary]


class NewCases(BaseModel):
    last_id: int
    items: list[CaseSummary]


class Decision(BaseModel):
    decision_id: int
    decision: Literal["confirm", "dismiss", "escalate"]
    note: str
    by: str
    role: str
    created_at: datetime


class LinkedEntity(BaseModel):
    entity_type: Literal["account", "device", "ip"]
    entity_id: str
    confirmed_fraud: bool
    hops_to_fraud: int | None
    linked_accounts: int | None
    community_accounts: int | None


class RingCase(BaseModel):
    case_id: int
    customer_id: str
    customer_name: str | None
    status: Status
    priority: float
    shared: list[str]  # what links it to this case, e.g. "device D123"


class CaseDetail(CaseSummary):
    decided_at: datetime | None
    alerts: list[TransactionOut]
    decisions: list[Decision]
    linked: list[LinkedEntity]
    ring: list[RingCase]


class DecisionIn(BaseModel):
    decision: Literal["confirm", "dismiss", "escalate"]
    note: str = Field(default="", max_length=2000)


class CaseStats(BaseModel):
    open: int
    escalated: int
    confirmed: int
    dismissed: int
    active_critical: int = 0  # open or escalated cases with priority 85 or more
    avg_minutes_to_decision: float | None
    analyst_agreement: float | None  # share of decided cases where the investigator agreed with TRACE (confirmed)


_LIST = """select k.*, c.name as customer_name, c.city from cases k left join customers c using (customer_id)"""
NEW_STATUS = {"confirm": "confirmed", "dismiss": "dismissed", "escalate": "escalated"}


@router.get("/stats", response_model=CaseStats)
def stats(c: Conn) -> dict:
    r = c.execute(text("""select count(*) filter (where status='open') as open, count(*) filter (where status='escalated') as escalated,
        count(*) filter (where status='confirmed') as confirmed, count(*) filter (where status='dismissed') as dismissed,
        count(*) filter (where status in ('open','escalated') and priority >= 85) as active_critical,
        avg(extract(epoch from decided_at - created_at) / 60) filter (where decided_at is not null) as avg_minutes_to_decision from cases""")).mappings().one()
    done = r["confirmed"] + r["dismissed"]
    return {**r, "avg_minutes_to_decision": round(float(r["avg_minutes_to_decision"]), 1) if r["avg_minutes_to_decision"] is not None else None,
            "analyst_agreement": round(r["confirmed"] / done, 3) if done else None}


@router.post("/rebuild")
def rebuild(c: Conn, user: Annotated[User, Depends(at_least("senior_investigator"))]) -> dict:
    """Group any alerts that are not in a case yet. The scoring job normally triggers this."""
    out = build_cases(c)
    audit.record(c, user.user_id, "cases.rebuild", "cases", "*", **out)
    c.commit()
    return out


@router.get("/cities", response_model=list[str])
def cities(c: Conn) -> list[str]:
    """Cities of customers who have cases, most cases first. For the case queue's city filter."""
    return list(c.execute(text("""select c.city from cases k join customers c using (customer_id) where c.city is not null
        group by c.city order by count(*) desc, c.city limit 100""")).scalars())


@router.get("/latest", response_model=NewCases)
def latest(c: Conn, after: Annotated[int | None, Query(ge=0)] = None) -> dict:
    """Cases opened after the given case id. The website asks every few seconds, to tell investigators about new cases."""
    last = c.execute(text("select coalesce(max(case_id), 0) from cases")).scalar_one()
    if after is None or last <= after:
        return dict(last_id=last, items=[])
    rows = c.execute(text(f"{_LIST} where k.case_id > :a and k.status = 'open' order by k.priority desc limit 5"), {"a": after}).mappings()
    return dict(last_id=last, items=[_summary(r) for r in rows])


@router.get("", response_model=CasePage)
def list_cases(c: Conn, status: Annotated[Literal["active", "open", "escalated", "confirmed", "dismissed", "all"], Query()] = "active",
               sort: Literal["priority", "newest"] = "priority", limit: Annotated[int, Query(ge=1, le=200)] = 50,
               offset: Annotated[int, Query(ge=0)] = 0, customer_id: str | None = None,
               q: Annotated[str, Query(max_length=80, description="Customer name, customer id, city or case number")] = "",
               band: Literal["critical", "high", "medium", "low"] | None = None,
               min_amount: Annotated[float | None, Query(ge=0)] = None,
               city: Annotated[str | None, Query(max_length=80)] = None, ring: Annotated[int | None, Query(ge=1)] = None,
               in_ring: bool = False) -> dict:
    where = {"active": "k.status in ('open','escalated')", "all": "true"}.get(status, "k.status = :s")
    if band:  # same bands as detection.scoring.risk_band
        where += {"critical": " and k.priority >= 85", "high": " and k.priority >= 60 and k.priority < 85",
                  "medium": " and k.priority >= 35 and k.priority < 60", "low": " and k.priority < 35"}[band]
    if min_amount is not None:
        where += " and k.total_amount >= :min_amount"
    if city:
        where += " and c.city = :city"
    if customer_id:
        where += " and k.customer_id = :cust"
    if ring:
        where += " and k.ring_id = :ring"
    if in_ring:
        where += " and k.ring_id is not null"
    q = q.strip()
    if q:  # position() looks for the plain text, so % and _ have no special meaning
        where += """ and (position(lower(:q) in lower(coalesce(c.name, '') || ' | ' || k.customer_id || ' | ' || coalesce(c.city, ''))) > 0
            or cast(k.case_id as text) = ltrim(:q, '#'))"""
    order = "k.priority desc, k.last_alert_ts desc, k.case_id" if sort == "priority" else "k.last_alert_ts desc, k.case_id"
    p: dict[str, Any] = dict(s=status, limit=limit, offset=offset, cust=customer_id, q=q, min_amount=min_amount, city=city, ring=ring)
    total = c.execute(text(f"select count(*) from cases k left join customers c using (customer_id) where {where}"), p).scalar_one()
    rows = c.execute(text(f"{_LIST} where {where} order by {order} limit :limit offset :offset"), p).mappings()
    return dict(total=total, items=[_summary(r) for r in rows])


def _summary(r: Any) -> dict:
    return {**r, "total_amount": float(r["total_amount"]), "top_reasons": r["top_reasons"] or []}


@router.get("/{case_id}", response_model=CaseDetail)
def case_detail(case_id: int, c: Conn) -> dict:
    r = c.execute(text(f"{_LIST} where k.case_id = :i"), {"i": case_id}).mappings().first()
    if r is None:
        raise HTTPException(404, "Case not found")
    alerts = [_txn(a) for a in c.execute(text(f"""{_SELECT} from case_alerts x join transactions t using (txn_id)
        left join txn_scores s using (txn_id) where x.case_id = :i order by t.ts, t.txn_id"""), {"i": case_id}).mappings()]
    decisions = c.execute(text("""select d.decision_id, d.decision, d.note, u.name as by, u.role, d.created_at from case_decisions d
        join users u using (user_id) where d.case_id = :i order by d.created_at, d.decision_id"""), {"i": case_id}).mappings().all()
    linked = c.execute(text("""
        with parts as (
          select distinct 'account' as entity_type, recipient_account as entity_id from transactions t join case_alerts x using (txn_id) where x.case_id = :i and recipient_account is not null
          union select 'account', account_id from transactions t join case_alerts x using (txn_id) where x.case_id = :i
          union select 'device', device_id from transactions t join case_alerts x using (txn_id) where x.case_id = :i and device_id is not null
          union select 'ip', ip_address from transactions t join case_alerts x using (txn_id) where x.case_id = :i and ip_address is not null)
        select p.entity_type, p.entity_id, coalesce(e.confirmed_fraud, false) as confirmed_fraud,
          case when e.hops_to_fraud >= 99 then null else e.hops_to_fraud end as hops_to_fraud, e.linked_accounts,
          (select count(*) from entity_risk y where y.community_id = e.community_id and y.entity_type = 'account') as community_accounts
        from parts p left join entity_risk e on e.entity_type = p.entity_type and e.entity_id = p.entity_id
        order by e.confirmed_fraud desc nulls last, e.hops_to_fraud nulls last, p.entity_type, p.entity_id"""), {"i": case_id}).mappings().all()
    return {**_summary(r), "decided_at": r["decided_at"], "alerts": alerts, "decisions": [dict(d) for d in decisions],
            "linked": [dict(x) for x in linked], "ring": _ring(c, r)}


def _ring(c: Conn, k: Any) -> list[dict]:
    """The other cases in this case's ring, and what each one shares with this case."""
    if k["ring_id"] is None:
        return []
    rows = c.execute(text("""with mine as (select distinct kind, v from case_alerts x join transactions t using (txn_id),
          lateral (values ('device', t.device_id), ('IP address', t.ip_address)) e(kind, v)
          where x.case_id = :i and v is not null)
        select k.case_id, k.customer_id, c.name as customer_name, k.status, k.priority,
          coalesce((select array_agg(distinct m.kind || ' ' || m.v) from case_alerts x join transactions t using (txn_id)
            join mine m on m.v in (t.device_id, t.ip_address) where x.case_id = k.case_id), '{}') as shared
        from cases k left join customers c using (customer_id) where k.ring_id = :r and k.case_id <> :i
        order by k.priority desc, k.case_id limit 50"""), {"i": k["case_id"], "r": k["ring_id"]}).mappings()
    return [{**r, "shared": sorted(r["shared"])[:5]} for r in rows]


@router.post("/{case_id}/decision", response_model=CaseDetail)
def decide(case_id: int, body: DecisionIn, c: Conn, user: CurrentUser) -> dict:
    """Confirm / dismiss / escalate. Escalated cases can only be closed by a senior investigator or admin."""
    note = body.note.strip()
    if body.decision != "confirm" and len(note) < 3:
        raise HTTPException(422, "Please add a short note explaining a dismissal or escalation")
    row = c.execute(text("select status from cases where case_id = :i for update"), {"i": case_id}).first()
    if row is None:
        raise HTTPException(404, "Case not found")
    status = row[0]
    if status in ("confirmed", "dismissed"):
        raise HTTPException(409, f"This case is already {status}")
    if status == "escalated" and body.decision == "escalate":
        raise HTTPException(409, "This case is already escalated")
    if status == "escalated" and RANK[user.role] < RANK["senior_investigator"]:
        raise HTTPException(403, "Escalated cases can only be closed by a senior investigator")
    final = body.decision != "escalate"
    c.execute(text("""update cases set status = :s, updated_at = clock_timestamp(),
        decided_at = case when :f then clock_timestamp() else null end, decided_by = case when :f then :u else null end where case_id = :i"""),
              dict(s=NEW_STATUS[body.decision], f=final, u=user.user_id, i=case_id))
    c.execute(text("insert into case_decisions (case_id, user_id, decision, note) values (:i, :u, :d, :n)"),
              dict(i=case_id, u=user.user_id, d=body.decision, n=note))
    if body.decision == "confirm":
        record_confirmed_fraud(c, case_id)
    audit.record(c, user.user_id, f"case.{body.decision}", "case", case_id, from_status=status, note=note)
    c.commit()
    return case_detail(case_id, c)
