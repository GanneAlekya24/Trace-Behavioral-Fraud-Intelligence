"""Turn alerts into cases. An investigator should open one case per situation, not 40 separate alerts.

Rule: alerts on the same customer that are at most GAP apart belong to the same case, as long as that case is
still open or escalated. After a case is confirmed or dismissed, a later alert starts a fresh case.
Afterwards the triage agent (agents/triage.py) links cases of different customers that form a ring.

Priority (0-100) = highest risk score + 1.5 per extra alert (max +15) + up to 5 for money at stake (₹50,000 each).
"""
import json
from collections import Counter
from datetime import timedelta

from sqlalchemy import Connection, text

GAP = timedelta(days=3)


def priority(max_risk: float, n_alerts: int, amount: float) -> float:
    return round(min(100.0, max_risk + min(15.0, 1.5 * (n_alerts - 1)) + min(5.0, amount / 50_000)), 1)


def top_reasons(reason_lists: list[list[dict]], k: int = 3) -> list[str]:
    """Most frequent reason texts across the case's alerts (ties: biggest model impact first)."""
    count: Counter[str] = Counter()
    impact: dict[str, float] = {}
    for reasons in reason_lists:
        for r in reasons or []:
            count[r["text"]] += 1
            impact[r["text"]] = max(impact.get(r["text"], 0.0), abs(float(r.get("impact", 0))))
    return [t for t, _ in sorted(count.items(), key=lambda x: (-x[1], -impact[x[0]], x[0]))[:k]]


def build_cases(c: Connection) -> dict[str, int]:
    """Assign every alert that has no case yet. Safe to run repeatedly."""
    c.execute(text("select pg_advisory_xact_lock(4242)"))
    alerts = c.execute(text("""select s.txn_id, s.customer_id, s.ts, s.risk_score, t.amount
        from txn_scores s join transactions t using (txn_id)
        where s.is_alert and not exists (select 1 from case_alerts a where a.txn_id = s.txn_id)
        order by s.ts, s.txn_id""")).mappings().all()
    live: dict[str, dict] = {}   # customer -> the case currently absorbing alerts
    states: dict[int, dict] = {}  # every case touched in this run, so none is left half-updated
    created = 0
    for a in alerts:
        cur = live.get(a["customer_id"])
        if cur is None:
            row = c.execute(text("""select case_id, max_risk, n_alerts, total_amount, first_alert_ts, last_alert_ts from cases
                where customer_id = :c and status in ('open','escalated') order by last_alert_ts desc limit 1"""),
                            {"c": a["customer_id"]}).mappings().first()
            cur = dict(row) if row else None
        if cur is None or a["ts"] - cur["last_alert_ts"] > GAP or a["ts"] < cur["first_alert_ts"] - GAP:
            cid = c.execute(text("""insert into cases (customer_id, priority, max_risk, n_alerts, total_amount, first_alert_ts, last_alert_ts)
                values (:c, 0, 0, 0, 0, :ts, :ts) returning case_id"""), dict(c=a["customer_id"], ts=a["ts"])).scalar_one()
            cur = dict(case_id=cid, max_risk=0.0, n_alerts=0, total_amount=0.0, first_alert_ts=a["ts"], last_alert_ts=a["ts"])
            created += 1
        cur["max_risk"] = max(float(cur["max_risk"]), float(a["risk_score"]))
        cur["n_alerts"] += 1
        cur["total_amount"] = float(cur["total_amount"]) + float(a["amount"])
        cur["first_alert_ts"], cur["last_alert_ts"] = min(cur["first_alert_ts"], a["ts"]), max(cur["last_alert_ts"], a["ts"])
        c.execute(text("insert into case_alerts (txn_id, case_id) values (:t, :c)"), dict(t=a["txn_id"], c=cur["case_id"]))
        live[a["customer_id"]] = states[cur["case_id"]] = cur
    for cur in states.values():
        reasons = [r[0] for r in c.execute(text("select s.reasons from case_alerts x join txn_scores s using (txn_id) where x.case_id = :c"),
                                           {"c": cur["case_id"]})]
        c.execute(text("""update cases set max_risk = :m, n_alerts = :n, total_amount = :a, first_alert_ts = :f, last_alert_ts = :l,
            priority = :p, top_reasons = cast(:r as jsonb), updated_at = clock_timestamp() where case_id = :id"""),
                  dict(m=cur["max_risk"], n=cur["n_alerts"], a=cur["total_amount"], f=cur["first_alert_ts"], l=cur["last_alert_ts"],
                       p=priority(cur["max_risk"], cur["n_alerts"], cur["total_amount"]), id=cur["case_id"],
                       r=json.dumps(top_reasons(reasons))))
    from ..agents.triage import link_rings  # imported here: triage reuses priority() from this module
    return dict(alerts_assigned=len(alerts), cases_created=created, cases_updated=len(states) - created, **link_rings(c))
