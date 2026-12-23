"""New payments for a live demo. They use the same fraud code as the dataset, but a real customer from the database.

Every payment made here has an id starting with LIVE-, so they can all be removed again.
"""
import uuid
from datetime import datetime, time, timedelta
from typing import Any, Literal

import numpy as np
from sqlalchemy import Connection, text

from .. import audit
from ..settings import settings
from .config import SimConfig
from .fraud import account_takeover, card_testing
from .replay import KafkaSink
from .world import World

Kind = Literal["account_takeover", "card_testing", "normal"]
PREFIX = "LIVE-"
FIELDS = ["customer_id", "account_id", "channel", "amount", "currency", "merchant_id", "merchant_category",
          "recipient_account", "device_id", "ip_address", "city", "country", "status"]


class LiveWorld(World):
    """Just enough of the simulated world to attack one existing customer."""

    def new_device(self, owner: str = "", attacker: bool = False) -> str:
        return f"D{PREFIX}{uuid.uuid4().hex[:6].upper()}"


def make_payments(c: Connection, kind: Kind) -> list[dict[str, Any]]:
    """Builds the payments, ready to send to the stream. Nothing is saved here."""
    latest = c.execute(text("select max(ts) from transactions")).scalar()
    if latest is None:
        raise ValueError("Load the data first")
    tomorrow = datetime.combine(latest.date() + timedelta(days=1), time())  # must be later than everything TRACE has seen
    rows = [_normal(c, tomorrow)] if kind == "normal" else _attack(c, kind, tomorrow)
    return [dict(txn_id=f"{PREFIX}{uuid.uuid4().hex[:10].upper()}", ts=r["ts"].strftime("%Y-%m-%d %H:%M:%S"),
                 **{f: r[f] for f in FIELDS}) for r in rows]


def send(c: Connection, kind: Kind) -> list[dict[str, Any]]:
    """Puts new payments on the stream, the way the bank's payment system would."""
    rows = make_payments(c, kind)
    cid = rows[0]["customer_id"]
    before = c.execute(text("select profile from customer_profiles where customer_id = :i"), {"i": cid}).scalar()
    audit.record(c, None, "demo.send", "customer", cid, kind=kind, payments=len(rows), profile_before=before)  # remove_all puts it back
    sink = KafkaSink(settings.kafka_bootstrap, settings.kafka_topic)
    for r in rows:
        sink.send(r)
    sink.close()
    return rows


def _attack(c: Connection, kind: Kind, start: datetime) -> list[dict]:
    victim = c.execute(text("""select c.customer_id, c.name, c.city, a.account_id, a.credit_limit from customers c join accounts a using (customer_id)
        where not exists (select 1 from txn_scores s where s.customer_id = c.customer_id and s.is_alert)
          and (select count(*) from transactions t where t.customer_id = c.customer_id) >= 40
          and (:card = false or a.credit_limit > 0)
        order by random() limit 1"""), {"card": kind == "card_testing"}).mappings().first()
    if victim is None:
        raise ValueError("No suitable customer is left for a demo attack")
    cid = victim["customer_id"]
    w = LiveWorld(cfg=SimConfig(), rng=np.random.default_rng(), pool=[cid], cust={cid: {**victim, "has_card": victim["credit_limit"] > 0}},
                  merchants=[dict(m) for m in c.execute(text("select merchant_id, category, city from merchants")).mappings()])
    known = list(c.execute(text("select entity_id from entity_risk where entity_type = 'account' and confirmed_fraud")).scalars())
    if known:  # the thief may send money to accounts already known for fraud
        w.ring_mules.append(dict(accounts=known, start=start - timedelta(days=30)))
    return account_takeover(w, start) if kind == "account_takeover" else card_testing(w, start)


def _normal(c: Connection, day: datetime) -> dict:
    """An everyday payment: one the customer has made before, at the same time of day."""
    r = c.execute(text(f"""select t.ts, {", ".join("t." + f for f in FIELDS)} from transactions t join txn_scores s using (txn_id)
        where s.risk_score < 5 and t.status = 'approved' and t.txn_id not like '{PREFIX}%' and extract(hour from t.ts) between 9 and 20
          and t.ts > (select max(ts) from transactions) - interval '30 days'
          and not exists (select 1 from txn_scores x where x.customer_id = t.customer_id and x.is_alert)
        order by random() limit 1""")).mappings().first()
    if r is None:
        raise ValueError("No everyday payment found to copy")
    return {**r, "amount": float(r["amount"]), "ts": datetime.combine(day.date(), r["ts"].time())}


def remove_all(c: Connection) -> int:
    """Deletes every demo payment, with its scores and cases, and restores the customers' profiles. The original data is not touched."""
    p = {"p": f"{PREFIX}%"}
    cases = list(c.execute(text("select distinct case_id from case_alerts where txn_id like :p"), p).scalars())
    c.execute(text("delete from case_alerts where txn_id like :p"), p)
    # only cases with nothing else left in them; their decisions and AI reports go with them
    c.execute(text("delete from cases k where case_id = any(:ids) and not exists (select 1 from case_alerts a where a.case_id = k.case_id)"), {"ids": cases})
    # put back what TRACE had learned about these customers before the first demo payment
    c.execute(text("""update customer_profiles p set profile = b.profile from (
        select distinct on (object_id) object_id, details -> 'profile_before' as profile from audit_log where action = 'demo.send'
          and audit_id > coalesce((select max(audit_id) from audit_log where action = 'demo.remove'), 0) order by object_id, audit_id) b
        where p.customer_id = b.object_id and jsonb_typeof(b.profile) = 'object'"""))
    for table in ("rule_hits", "fraud_confirmations", "txn_scores"):
        c.execute(text(f"delete from {table} where txn_id like :p"), p)
    n = c.execute(text("delete from transactions where txn_id like :p"), p).rowcount
    audit.record(c, None, "demo.remove", "transactions", PREFIX, payments=n)
    return n
