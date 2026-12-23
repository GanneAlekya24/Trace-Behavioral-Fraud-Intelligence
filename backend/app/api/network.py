"""Neighbourhood graph around a customer: who they share devices, IPs and payees with."""
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import text

from .deps import Conn, viewer

router = APIRouter(prefix="/api/network", tags=["network"], dependencies=[Depends(viewer)])


class Node(BaseModel):
    id: str
    type: Literal["account", "device", "ip"]
    label: str
    focus: bool
    confirmed_fraud: bool
    hops_to_fraud: int | None
    alerts: int
    customer_id: str | None = None


class Edge(BaseModel):
    source: str
    target: str
    kind: Literal["USED_DEVICE", "USED_IP", "PAID"]
    count: int
    amount: float | None = None


class Graph(BaseModel):
    nodes: list[Node]
    edges: list[Edge]
    truncated: bool


class LinkedAccount(BaseModel):
    account_id: str
    customer_id: str | None
    customer_name: str | None
    city: str | None
    relation: Literal["used", "owner", "paid", "paid_by"]  # how this account is connected to the entity asked about
    txns: int
    amount: float | None
    first_ts: datetime | None
    last_ts: datetime | None
    alerts: int
    confirmed_fraud: bool


class EntityLinks(BaseModel):
    entity_type: Literal["account", "device", "ip"]
    entity_id: str
    confirmed_fraud: bool
    hops_to_fraud: int | None
    community_accounts: int | None
    community_confirmed: int | None
    total: int  # all linked accounts; `accounts` holds at most 50, busiest first
    accounts: list[LinkedAccount]


@router.get("/entities/{entity_type}/{entity_id}", response_model=EntityLinks)
def entity_links(entity_type: Literal["account", "device", "ip"], entity_id: str, c: Conn) -> dict:
    """Every account linked to a device, IP address or account: who used it, or who it paid and was paid by."""
    if entity_type == "account":
        if c.execute(text("select 1 from accounts where account_id = :i"), {"i": entity_id}).first() is None and \
           c.execute(text("select 1 from transactions where recipient_account = :i limit 1"), {"i": entity_id}).first() is None:
            raise HTTPException(404, "Account not found")
        links = """select account_id as k, 'owner' as relation, 0 as txns, null::numeric as amount, null::timestamp as first_ts, null::timestamp as last_ts
                     from accounts where account_id = :i
                   union all select recipient_account, 'paid', count(*), sum(amount), min(ts), max(ts) from transactions
                     where account_id = :i and recipient_account is not null group by recipient_account
                   union all select account_id, 'paid_by', count(*), sum(amount), min(ts), max(ts) from transactions
                     where recipient_account = :i group by account_id"""
    else:
        col = "device_id" if entity_type == "device" else "ip_address"
        links = f"""select account_id as k, 'used' as relation, count(*) as txns, sum(amount) as amount, min(ts) as first_ts, max(ts) as last_ts
                    from transactions where {col} = :i group by account_id"""
    total = c.execute(text(f"select count(*) from ({links}) x"), {"i": entity_id}).scalar_one()
    if total == 0 and entity_type != "account":
        raise HTTPException(404, f"{'Device' if entity_type == 'device' else 'IP address'} not found")
    rows = c.execute(text(f"""select l.k as account_id, a.customer_id, cu.name as customer_name, cu.city, l.relation, l.txns, l.amount,
            l.first_ts, l.last_ts, coalesce(e.confirmed_fraud, false) as confirmed_fraud,
            (select count(*) from txn_scores s where s.customer_id = a.customer_id and s.is_alert) as alerts
        from ({links}) l left join accounts a on a.account_id = l.k left join customers cu on cu.customer_id = a.customer_id
        left join entity_risk e on e.entity_type = 'account' and e.entity_id = l.k
        order by l.relation = 'owner' desc, e.confirmed_fraud desc nulls last, l.txns desc, l.k limit 50"""), {"i": entity_id}).mappings().all()
    risk = c.execute(text("""select e.confirmed_fraud, e.hops_to_fraud,
        (select count(*) from entity_risk x where x.community_id = e.community_id and x.entity_type = 'account') as community_accounts,
        (select count(*) from entity_risk x where x.community_id = e.community_id and x.confirmed_fraud) as community_confirmed
        from entity_risk e where e.entity_type = :t and e.entity_id = :i"""), {"t": entity_type, "i": entity_id}).mappings().first()
    hop = risk["hops_to_fraud"] if risk and risk["hops_to_fraud"] is not None and risk["hops_to_fraud"] < 99 else None
    has_community = bool(risk and risk["community_accounts"])
    return dict(entity_type=entity_type, entity_id=entity_id, confirmed_fraud=bool(risk and risk["confirmed_fraud"]), hops_to_fraud=hop,
                community_accounts=risk["community_accounts"] if has_community else None,
                community_confirmed=risk["community_confirmed"] if has_community else None, total=total,
                accounts=[{**r, "amount": float(r["amount"]) if r["amount"] is not None else None} for r in rows])


@router.get("/customers/{customer_id}", response_model=Graph)
def customer_network(customer_id: str, c: Conn, limit: Annotated[int, Query(ge=10, le=150)] = 60) -> dict:
    acct = c.execute(text("select account_id from accounts where customer_id = :i order by account_id limit 1"), {"i": customer_id}).scalar()
    if acct is None:
        raise HTTPException(404, "Customer not found")
    q = lambda sql, **p: c.execute(text(sql), p).mappings().all()  # noqa: E731
    dev = q("select device_id as k, count(*) as n from transactions where account_id = :a and device_id is not null group by 1", a=acct)
    ips = q("select ip_address as k, count(*) as n from transactions where account_id = :a and ip_address is not null group by 1", a=acct)
    out = q("select recipient_account as k, count(*) as n, sum(amount) as amt from transactions where account_id = :a and recipient_account is not null group by 1", a=acct)
    inc = q("select account_id as k, count(*) as n, sum(amount) as amt from transactions where recipient_account = :a group by 1", a=acct)
    me = f"account:{acct}"
    edges: list[tuple[str, str, str, int, float | None]] = []
    for r in dev:
        edges.append((me, f"device:{r['k']}", "USED_DEVICE", r["n"], None))
    for r in ips:
        edges.append((me, f"ip:{r['k']}", "USED_IP", r["n"], None))
    for r in out:
        edges.append((me, f"account:{r['k']}", "PAID", r["n"], float(r["amt"])))
    for r in inc:
        edges.append((f"account:{r['k']}", me, "PAID", r["n"], float(r["amt"])))
    # second ring: other accounts using the same devices / IPs / paying the same payees
    devs, ipl, pay = [r["k"] for r in dev], [r["k"] for r in ips], [r["k"] for r in out]
    if devs:
        for r in q("select account_id as a, device_id as k, count(*) as n from transactions where device_id = any(:d) and account_id <> :a group by 1, 2", d=devs, a=acct):
            edges.append((f"account:{r['a']}", f"device:{r['k']}", "USED_DEVICE", r["n"], None))
    if ipl:
        for r in q("select account_id as a, ip_address as k, count(*) as n from transactions where ip_address = any(:d) and account_id <> :a group by 1, 2", d=ipl, a=acct):
            edges.append((f"account:{r['a']}", f"ip:{r['k']}", "USED_IP", r["n"], None))
    if pay:
        for r in q("select account_id as a, recipient_account as k, count(*) as n, sum(amount) as amt from transactions where recipient_account = any(:d) and account_id <> :a group by 1, 2", d=pay, a=acct):
            edges.append((f"account:{r['a']}", f"account:{r['k']}", "PAID", r["n"], float(r["amt"])))
    ids = {x for e in edges for x in e[:2]} | {me}
    by_type: dict[str, list[str]] = {"account": [], "device": [], "ip": []}
    for i in ids:
        t, k = i.split(":", 1)
        by_type[t].append(k)
    risk = {(r["entity_type"], r["entity_id"]): r for r in q(
        "select entity_type, entity_id, confirmed_fraud, hops_to_fraud from entity_risk where (entity_type, entity_id) in "
        "(select 'account', unnest(cast(:a as text[])) union all select 'device', unnest(cast(:d as text[])) union all select 'ip', unnest(cast(:p as text[])))",
        a=by_type["account"], d=by_type["device"], p=by_type["ip"])}
    own = {r["account_id"]: r for r in q("""select a.account_id, a.customer_id, (select count(*) from txn_scores s where s.customer_id = a.customer_id and s.is_alert) as alerts
        from accounts a where a.account_id = any(:a)""", a=by_type["account"])}

    def node(i: str) -> dict:
        t, k = i.split(":", 1)
        rk = risk.get((t, k))
        hop = rk["hops_to_fraud"] if rk and rk["hops_to_fraud"] is not None and rk["hops_to_fraud"] < 99 else None
        o = own.get(k) if t == "account" else None
        return dict(id=i, type=t, label=k, focus=(i == me), confirmed_fraud=bool(rk and rk["confirmed_fraud"]),
                    hops_to_fraud=hop, alerts=int(o["alerts"]) if o else 0, customer_id=o["customer_id"] if o else None)

    nodes = [node(i) for i in ids]
    # keep the focus node, then the riskiest / most alerting neighbours, up to `limit`
    nodes.sort(key=lambda n: (not n["focus"], not n["confirmed_fraud"], n["hops_to_fraud"] if n["hops_to_fraud"] is not None else 99, -n["alerts"], n["id"]))
    kept = {n["id"] for n in nodes[:limit]}
    merged: dict[tuple[str, str, str], list] = {}
    for s, t, k, n, a in edges:
        if s in kept and t in kept:
            m = merged.setdefault((s, t, k), [0, 0.0 if a is not None else None])
            m[0] += n
            if a is not None:
                m[1] = (m[1] or 0.0) + a
    return dict(nodes=nodes[:limit], truncated=len(nodes) > limit,
                edges=[dict(source=s, target=t, kind=k, count=v[0], amount=v[1]) for (s, t, k), v in merged.items()])
