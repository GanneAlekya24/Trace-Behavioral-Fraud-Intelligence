"""Live demo payments, new-case notifications, case search, and cases that arrive late."""
import os
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from app.cases.build import build_cases
from app.detection.live import LiveScorer
from app.detection.store import LiveStore
from app.ingest.mapping import Transaction
from app.simulator import attack
from app.simulator.attack import make_payments
from tests.test_cases import client, engine, signed  # noqa: F401  (shared fixtures)

pytestmark = pytest.mark.skipif(not os.getenv("TEST_POSTGRES_URL"), reason="set TEST_POSTGRES_URL to run DB tests")


@pytest.fixture(scope="module")
def victim(engine):  # noqa: F811
    """C9 has a long quiet history and a card, so it can be attacked."""
    with engine.begin() as c:
        build_cases(c)
        c.execute(text("insert into customers values ('C9','Quiet One',40,'salaried','Pune','MH',50000,'9000000000')"))
        c.execute(text("insert into accounts values ('A9','C9','savings','2020-01-01',50000)"))
        c.execute(text("insert into merchants values ('M1','electronics','ONLINE')"))
        c.execute(text("insert into customer_profiles (customer_id, profile) values ('C9', '{\"devices\": [\"DQ\"]}')"))
        for i in range(45):
            p = dict(t=f"Q{i}", ts=datetime(2026, 9, 20, 12) + timedelta(hours=i % 5, days=i // 5))
            c.execute(text("""insert into transactions (txn_id, ts, customer_id, account_id, channel, amount, status, device_id, city, country)
                values (:t,:ts,'C9','A9','UPI',300,'approved','DQ','Pune','IN')"""), p)
            c.execute(text("""insert into txn_scores (txn_id, customer_id, ts, risk_score, behavior_score, graph_score, model_score, is_alert, model_version)
                values (:t,'C9',:ts,1,0,0,0,false,'v')"""), p)
    return engine


@pytest.mark.parametrize("kind", ["account_takeover", "card_testing", "normal"])
def test_demo_payments_are_valid_and_newer_than_everything(victim, kind):
    with victim.connect() as c:
        rows, latest = make_payments(c, kind), c.execute(text("select max(ts) from transactions")).scalar()
    for r in rows:
        t = Transaction.model_validate(r)  # the same check the real stream uses; unknown labels would be ignored, so check them too
        assert t.ts > latest and t.customer_id == "C9" and "is_fraud" not in r and "scenario" not in r
    assert (len(rows) == 1) == (kind == "normal")


def test_send_watch_and_remove(client, victim, monkeypatch):  # noqa: F811
    sent: list[dict] = []
    monkeypatch.setattr(attack, "KafkaSink", lambda *a: SimpleNamespace(send=sent.append, close=lambda: None))
    ana = signed(client, "ana")
    with victim.begin() as c:
        rows = attack.send(c, "account_takeover")
    assert rows == sent and len(sent) >= 2

    last = ana.get("/api/cases/latest").json()
    assert last["items"] == []
    with victim.begin() as c:
        for s in sent:
            c.execute(text("insert into transactions (txn_id, ts, customer_id, account_id, channel, amount, status) values (:txn_id,:ts,:customer_id,:account_id,:channel,:amount,:status)"), s)
            c.execute(text("""insert into txn_scores (txn_id, customer_id, ts, risk_score, behavior_score, graph_score, model_score, is_alert, model_version, reasons)
                values (:txn_id,:customer_id,:ts,95,0,0,0,true,'v','[{"text":"New device"}]')"""), s)
        c.execute(text("update customer_profiles set profile = '{\"devices\": [\"thief\"]}' where customer_id = 'C9'"))
        build_cases(c)
    new = ana.get("/api/cases/latest", params=dict(after=last["last_id"])).json()
    assert [i["customer_id"] for i in new["items"]] == ["C9"] and new["last_id"] == new["items"][0]["case_id"]

    with victim.begin() as c:
        assert attack.remove_all(c) == len(sent)
    with victim.connect() as c:
        assert c.execute(text("select profile from customer_profiles where customer_id = 'C9'")).scalar() == {"devices": ["DQ"]}
        assert c.execute(text("select count(*) from cases where customer_id = 'C9'")).scalar() == 0
        assert c.execute(text("select count(*) from transactions where customer_id = 'C9'")).scalar() == 45  # the original data stays


def test_case_search(client, victim):  # noqa: F811
    ana = signed(client, "ana")
    found = lambda q: {i["customer_id"] for i in ana.get("/api/cases", params=dict(status="all", q=q)).json()["items"]}  # noqa: E731
    assert found("cust 2") == {"C2"} and found("c3") == {"C3"} and found("%") == set() and found("nobody") == set()
    first = ana.get("/api/cases?status=all").json()["items"][0]
    assert first["case_id"] in [i["case_id"] for i in ana.get("/api/cases", params=dict(status="all", q=f"#{first['case_id']}")).json()["items"]]


def test_alert_scored_before_it_is_saved_still_becomes_a_case(victim):
    t = dict(txn_id="LATE1", customer_id="C2", ts=datetime(2026, 12, 20))
    s = LiveScorer(None, SimpleNamespace(profile=lambda cid: {}), LiveStore(victim))
    s.score = lambda txns: ([dict(**t, risk_score=91, behavior_score=1, graph_score=1, model_score=1, is_alert=True,
                                  model_version="v", reasons=[], features={})], [])
    s.handle([t])
    assert s.waiting  # the payment itself is not saved yet
    with victim.begin() as c:
        c.execute(text("insert into transactions (txn_id, ts, customer_id, account_id, channel, amount, status) values ('LATE1','2026-12-20','C2','A2','UPI',900,'approved')"))
    s.make_cases()
    with victim.connect() as c:
        assert not s.waiting and c.execute(text("select count(*) from case_alerts where txn_id = 'LATE1'")).scalar() == 1
