"""Emerging patterns (found by the pattern discovery agent) and the rules gap page."""
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import text

from .. import audit
from ..agents.patterns import discover
from ..auth.users import User
from ..detection.rules import RULES
from .deps import Conn, at_least, viewer
from .detection import _SELECT, _model_file, _txn
from .schemas import TransactionOut

router = APIRouter(prefix="/api", tags=["patterns"], dependencies=[Depends(viewer)])
PatternStatus = Literal["pending", "approved", "rejected"]


class PatternOut(BaseModel):
    pattern_id: int
    status: PatternStatus
    title: str
    description: str
    facts: dict[str, Any]
    created_at: datetime
    decided_at: datetime | None
    decided_by: str | None
    note: str
    new_matches: int  # payments scored after approval that matched it


class PatternDetail(PatternOut):
    payments: list[TransactionOut]


class PatternDecisionIn(BaseModel):
    decision: Literal["approve", "reject"]
    note: str = Field(default="", max_length=2000)


_PATTERNS = """select p.pattern_id, p.status, p.title, p.description, p.facts, p.created_at, p.decided_at, u.name as decided_by, p.note,
    case when p.status = 'approved' then (select count(*) from txn_scores s where s.reasons is not null
      and s.reasons @> jsonb_build_array(jsonb_build_object('code', 'PATTERN', 'value', p.pattern_id))) else 0 end as new_matches
    from patterns p left join users u on u.user_id = p.decided_by"""


@router.get("/patterns", response_model=list[PatternOut])
def patterns(c: Conn, status: Literal["pending", "approved", "rejected", "all"] = "pending") -> list[dict]:
    where = "true" if status == "all" else "p.status = :s"
    return [dict(r) for r in c.execute(text(f"{_PATTERNS} where {where} order by p.pattern_id desc limit 100"), {"s": status}).mappings()]


@router.get("/patterns/{pattern_id}", response_model=PatternDetail)
def pattern(pattern_id: int, c: Conn) -> dict:
    r = c.execute(text(f"{_PATTERNS} where p.pattern_id = :i"), {"i": pattern_id}).mappings().first()
    if r is None:
        raise HTTPException(404, "Pattern not found")
    rows = c.execute(text(f"""{_SELECT} from pattern_members m join transactions t using (txn_id) left join txn_scores s using (txn_id)
        where m.pattern_id = :i order by s.risk_score desc nulls last, t.ts limit 100"""), {"i": pattern_id}).mappings()
    return {**r, "payments": [_txn(x) for x in rows]}


@router.post("/patterns/{pattern_id}/decision", response_model=PatternDetail)
def decide_pattern(pattern_id: int, body: PatternDecisionIn, c: Conn,
                   user: Annotated[User, Depends(at_least("senior_investigator"))]) -> dict:
    """Approving changes how TRACE scores new payments, so only senior investigators and admins can decide."""
    note = body.note.strip()
    if body.decision == "reject" and len(note) < 3:
        raise HTTPException(422, "Please add a short note explaining why this is not a real pattern")
    status = c.execute(text("select status from patterns where pattern_id = :i for update"), {"i": pattern_id}).scalar()
    if status is None:
        raise HTTPException(404, "Pattern not found")
    if status != "pending":
        raise HTTPException(409, f"This pattern is already {status}")
    new = "approved" if body.decision == "approve" else "rejected"
    c.execute(text("""update patterns set status = :s, decided_at = clock_timestamp(), decided_by = :u, note = :n where pattern_id = :i"""),
              dict(s=new, u=user.user_id, n=note, i=pattern_id))
    audit.record(c, user.user_id, f"pattern.{body.decision}", "pattern", pattern_id, note=note)
    c.commit()
    return pattern(pattern_id, c)


@router.post("/patterns/discover")
def run_discovery(c: Conn, user: Annotated[User, Depends(at_least("senior_investigator"))]) -> dict[str, int]:
    """Look for new emerging patterns now (the trainer also does this after every retraining)."""
    out = discover(c)
    audit.record(c, user.user_id, "patterns.discover", "patterns", "*", **out)
    c.commit()
    return out


# ---------- rules gap ----------
class RuleRow(BaseModel):
    rule_id: str
    name: str
    description: str
    hits: int
    confirmed_fraud: int
    also_trace_alert: int
    precision: float | None


class GapTxn(TransactionOut):
    case_id: int | None


class GapSide(BaseModel):
    total: int
    amount: float
    examples: list[GapTxn]


class RulesGap(BaseModel):
    confirmed_fraud: int
    both: int
    trace_only: GapSide
    rules_only: GapSide
    neither: int
    rules: list[RuleRow]
    exam: dict[str, Any] | None  # the honest test: unseen period, marked against the full answers


@router.get("/rules-gap", response_model=RulesGap)
def rules_gap(c: Conn, limit: Annotated[int, Query(ge=1, le=100)] = 25) -> dict:
    """Confirmed fraud that TRACE caught but the legacy rules missed, and the other way round."""
    counts = c.execute(text("""with f as (select f.txn_id, s.is_alert as trace, exists (select 1 from rule_hits h where h.txn_id = f.txn_id) as rules
            from fraud_confirmations f join txn_scores s using (txn_id))
        select count(*) as total, count(*) filter (where trace and rules) as both, count(*) filter (where not trace and not rules) as neither
        from f""")).mappings().one()

    def side(trace: bool) -> dict:
        cond = ("s.is_alert and not exists (select 1 from rule_hits h where h.txn_id = t.txn_id)" if trace
                else "not s.is_alert and exists (select 1 from rule_hits h where h.txn_id = t.txn_id)")
        base = f"from fraud_confirmations f join transactions t using (txn_id) join txn_scores s using (txn_id) where {cond}"
        n, amount = c.execute(text(f"select count(*), coalesce(sum(t.amount), 0) {base}")).one()
        rows = c.execute(text(f"""{_SELECT}, (select x.case_id from case_alerts x where x.txn_id = t.txn_id) as case_id {base}
            order by t.amount desc, t.txn_id limit :l"""), {"l": limit}).mappings()
        return dict(total=n, amount=float(amount), examples=[{**_txn(r).model_dump(), "case_id": r["case_id"]} for r in rows])

    stats = {r["rule_id"]: r for r in c.execute(text("""select h.rule_id, count(*) as hits, count(f.txn_id) as confirmed_fraud,
            count(*) filter (where s.is_alert) as also_trace_alert
        from rule_hits h left join fraud_confirmations f using (txn_id) left join txn_scores s using (txn_id) group by h.rule_id""")).mappings()}
    rules = []
    for r in RULES:
        st = stats.get(r.rule_id, {"hits": 0, "confirmed_fraud": 0, "also_trace_alert": 0})
        rules.append(dict(rule_id=r.rule_id, name=r.name, description=r.description, hits=st["hits"], confirmed_fraud=st["confirmed_fraud"],
                          also_trace_alert=st["also_trace_alert"], precision=round(st["confirmed_fraud"] / st["hits"], 4) if st["hits"] else None))
    try:
        ev = _model_file("evaluation.json")
        exam = {k: ev.get(k) for k in ("test_from", "test_to", "transactions", "fraud", "overlap", "scenarios")}
    except HTTPException:
        exam = None
    return dict(confirmed_fraud=counts["total"], both=counts["both"], neither=counts["neither"],
                trace_only=side(True), rules_only=side(False), rules=rules, exam=exam)
