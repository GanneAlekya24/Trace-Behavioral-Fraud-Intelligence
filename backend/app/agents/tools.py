"""The investigation agent's tools. Each reads one kind of evidence about one case from the database.

Every tool returns plain JSON, kept short (the free Groq plan limits how much text a request may carry).
The customer's name and phone number are never returned.
"""
import json
from collections.abc import Callable
from typing import Any

from sqlalchemy import Connection, text

MAX_CHARS = 1800  # per tool answer
CASE_CHARS = 4000  # the case itself gets more room: it is the evidence that matters most


def _compact(t: dict[str, Any]) -> dict[str, Any]:
    keep = ("txn_id", "ts", "amount", "channel", "merchant_category", "recipient_account", "device_id", "ip_address", "city", "country", "status")
    return {k: (str(t[k]) if k == "ts" else float(t[k]) if k == "amount" else t[k]) for k in keep if t.get(k) is not None}


def case_alerts(c: Connection, case_id: int) -> dict[str, Any]:
    k = c.execute(text("""select case_id, customer_id, status, priority, max_risk, n_alerts, total_amount, first_alert_ts, last_alert_ts,
        ring_size from cases where case_id = :i"""), {"i": case_id}).mappings().one()
    rows = c.execute(text("""select t.*, s.risk_score, s.reasons from case_alerts x join transactions t using (txn_id)
        join txn_scores s using (txn_id) where x.case_id = :i order by s.risk_score desc, t.ts limit 12"""), {"i": case_id}).mappings()
    alerts = [dict(_compact(r), risk=round(float(r["risk_score"])), reasons=[x["text"] for x in (r["reasons"] or [])][:3]) for r in rows]
    return dict(case={k_: (str(v) if hasattr(v, "isoformat") else float(v) if k_ in ("total_amount",) else v) for k_, v in k.items()},
                alerts_shown=len(alerts), alerts=alerts)


def customer_profile(c: Connection, case_id: int) -> dict[str, Any]:
    r = c.execute(text("""select cu.age, cu.segment, cu.city, cu.monthly_income, a.account_opened, a.credit_limit, p.profile
        from cases k join customers cu using (customer_id) join accounts a using (customer_id)
        left join customer_profiles p using (customer_id) where k.case_id = :i order by a.account_id limit 1"""), {"i": case_id}).mappings().one()
    p = r["profile"] or {}
    usual = dict(transactions=p.get("transactions"), per_week=p.get("txns_per_week"), largest_payment=p.get("max_amount"),
                 typical_amount=p.get("typical_amount"), channels=p.get("channels"), cities=p.get("cities"), countries=p.get("countries"),
                 devices=len(p.get("devices", [])), networks=len(p.get("ips", [])), known_payees=p.get("known_payees"))
    return dict(age=r["age"], segment=r["segment"], home_city=r["city"], monthly_income=r["monthly_income"],
                account_opened=str(r["account_opened"])[:10], credit_limit=r["credit_limit"], learned_normal_behaviour=usual)


def transaction_history(c: Connection, case_id: int) -> dict[str, Any]:
    rows = c.execute(text("""select t.* from cases k join transactions t using (customer_id)
        where k.case_id = :i and t.ts < k.first_alert_ts order by t.ts desc limit 15"""), {"i": case_id}).mappings()
    before = [_compact(r) for r in rows]
    n = c.execute(text("select count(*) from cases k join transactions t using (customer_id) where k.case_id = :i and t.ts < k.first_alert_ts"),
                  {"i": case_id}).scalar_one()
    return dict(payments_before_first_alert=n, latest_before_first_alert=before)


def network(c: Connection, case_id: int) -> dict[str, Any]:
    linked = c.execute(text("""
        with parts as (select distinct e.kind, e.v from case_alerts x join transactions t using (txn_id),
          lateral (values ('account', t.recipient_account), ('device', t.device_id), ('ip', t.ip_address)) e(kind, v) where x.case_id = :i and e.v is not null)
        select p.kind, p.v as id, coalesce(e.confirmed_fraud, false) as confirmed_fraud,
          case when e.hops_to_fraud >= 99 or e.hops_to_fraud is null then null else e.hops_to_fraud end as hops_to_fraud, e.linked_accounts
        from parts p left join entity_risk e on e.entity_type = p.kind and e.entity_id = p.v
        order by e.confirmed_fraud desc nulls last, e.hops_to_fraud nulls last limit 12"""), {"i": case_id}).mappings()
    ring = c.execute(text("""select o.case_id, o.status, o.customer_id as other_customer from cases k join cases o on o.ring_id = k.ring_id and o.case_id <> k.case_id
        where k.case_id = :i order by o.priority desc limit 8"""), {"i": case_id}).mappings()
    return dict(linked_entities=[dict(r) for r in linked],
                other_customers_cases_in_same_ring=[dict(r) for r in ring])  # named so the AI never mistakes them for this case


def similar_cases(c: Connection, case_id: int) -> dict[str, Any]:
    """Decided cases whose top reasons overlap most with this one, with the investigator's decision and note."""
    rows = c.execute(text("""select o.case_id, o.status, o.top_reasons, o.total_amount, o.n_alerts,
          (select count(*) from jsonb_array_elements_text(o.top_reasons) r where k.top_reasons ? r) as shared_reasons,
          (select d.note from case_decisions d where d.case_id = o.case_id order by d.created_at desc limit 1) as note
        from cases k join cases o on o.case_id <> k.case_id and o.status in ('confirmed', 'dismissed')
        where k.case_id = :i order by shared_reasons desc, abs(o.max_risk - k.max_risk) limit 5"""), {"i": case_id}).mappings()
    out = [dict(r, total_amount=float(r["total_amount"])) for r in rows if r["shared_reasons"] > 0]
    return dict(similar_decided_cases=out, note="Empty means no decided case shares a top reason with this one." if not out else "")


def rule_hits(c: Connection, case_id: int) -> dict[str, Any]:
    from ..detection.rules import RULES
    names = {r.rule_id: f"{r.name}: {r.description}" for r in RULES}
    rows = c.execute(text("""select h.rule_id, count(*) as payments, array_agg(h.txn_id order by h.txn_id) as txn_ids
        from case_alerts x join rule_hits h using (txn_id) where x.case_id = :i group by h.rule_id order by 2 desc"""), {"i": case_id}).mappings()
    hits = [dict(rule=names.get(r["rule_id"], r["rule_id"]), payments=r["payments"], txn_ids=r["txn_ids"][:5]) for r in rows]
    return dict(legacy_rule_hits=hits, note="No legacy rule fired on this case's payments." if not hits else "")


Tool = Callable[[Connection, int], dict[str, Any]]
TOOLS: dict[str, tuple[Tool, str]] = {
    "get_case_alerts": (case_alerts, "The case and its riskiest alerted payments, with TRACE's reasons."),
    "get_customer_profile": (customer_profile, "Who the customer is and their learned normal behaviour (amounts, channels, places, devices)."),
    "get_transaction_history": (transaction_history, "The customer's latest payments before the first alert."),
    "get_network": (network, "Accounts, devices and networks the case touches, their links to confirmed fraud, and other cases in the same ring."),
    "get_similar_cases": (similar_cases, "Past cases with similar reasons that an investigator already confirmed or dismissed."),
    "get_rule_hits": (rule_hits, "Which of the bank's legacy rules fired on the case's payments."),
}


def tool_specs() -> list[dict[str, Any]]:
    """OpenAI-style function definitions. The case is fixed by the server, so the tools take no arguments."""
    return [dict(type="function", function=dict(name=n, description=d, parameters=dict(type="object", properties={}, additionalProperties=False)))
            for n, (_, d) in TOOLS.items()]


def _dump(obj: Any) -> str:
    return json.dumps(obj, default=str, ensure_ascii=False, separators=(",", ":"))


def fit(obj: dict[str, Any], limit: int = MAX_CHARS) -> str:
    """JSON no longer than `limit`: drops the last item of the longest list until it fits, and says how many."""
    obj = {k: (list(v) if isinstance(v, list) else v) for k, v in obj.items()}
    dropped = 0
    while len(_dump(obj)) > limit:
        lists = [k for k, v in obj.items() if isinstance(v, list) and v]
        if not lists:
            break
        obj[max(lists, key=lambda k: len(_dump(obj[k])))].pop()
        dropped += 1
    if dropped:
        obj["items_left_out_for_length"] = dropped
    return _dump(obj)


def run_tool(c: Connection, name: str, case_id: int) -> str:
    return fit(TOOLS[name][0](c, case_id), CASE_CHARS if name == "get_case_alerts" else MAX_CHARS)
