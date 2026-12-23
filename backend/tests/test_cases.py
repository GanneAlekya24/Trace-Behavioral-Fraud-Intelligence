import json
import os
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.api.deps import get_engine
from app.api.main import app
from app.auth.users import save_user
from app.cases.build import build_cases, priority, top_reasons

pytestmark = pytest.mark.skipif(not os.getenv("TEST_POSTGRES_URL"), reason="set TEST_POSTGRES_URL to run DB tests")
PW = "a-test-password"
T0 = datetime(2026, 9, 1, 12, 0)


def reason(t: str, impact: float = 1.0) -> dict:
    return dict(code="x", text=t, source="model", feature="f", value=1, impact=impact)


@pytest.fixture(scope="module")
def engine():
    url, root = os.environ["TEST_POSTGRES_URL"], Path(__file__).parents[1]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    e = create_engine(url)
    with e.begin() as c:
        for i in (1, 2, 3):
            c.execute(text("insert into customers values (:c,:n,40,'salaried','Pune','MH',50000,'9000000000')"), dict(c=f"C{i}", n=f"Cust {i}"))
            c.execute(text("insert into accounts values (:a,:c,'savings','2020-01-01',0)"), dict(a=f"A{i}", c=f"C{i}"))
        n = 0

        def alert(cust: int, when: datetime, risk: float, dev: str, alert_: bool = True, rcpt: str | None = None):
            nonlocal n
            n += 1
            c.execute(text("""insert into transactions (txn_id, ts, customer_id, account_id, channel, amount, status, device_id, recipient_account)
                values (:t,:ts,:c,:a,'UPI',20000,'approved',:d,:r)"""), dict(t=f"T{n}", ts=when, c=f"C{cust}", a=f"A{cust}", d=dev, r=rcpt))
            c.execute(text("""insert into txn_scores (txn_id, customer_id, ts, risk_score, behavior_score, graph_score, model_score, is_alert, model_version, reasons)
                values (:t,:c,:ts,:r,0,0,0,:al,'v',cast(:rs as jsonb))"""),
                      dict(t=f"T{n}", c=f"C{cust}", ts=when, r=risk, al=alert_, rs=json.dumps([reason("New device"), reason("Large amount", 2)])))

        alert(1, T0, 90, "DX"); alert(1, T0 + timedelta(days=1), 70, "DX"); alert(1, T0 + timedelta(days=2), 65, "DX", rcpt="A2")
        alert(1, T0 + timedelta(days=10), 80, "DX")            # far later -> separate case
        alert(1, T0 + timedelta(days=3), 99, "DX", alert_=False)   # not an alert: ignored
        alert(2, T0 + timedelta(hours=5), 75, "DX"); alert(3, T0, 62, "D3")
        c.execute(text("insert into entity_risk values ('device','DX',true,0,3,0.1,0.9,7),('account','A2',false,1,1,0.1,0.2,7)"))
        save_user(c, "ana", "Ana", "analyst", PW); save_user(c, "sam", "Sam", "senior_investigator", PW)
    return e


@pytest.fixture()
def client(engine):
    app.dependency_overrides[get_engine] = lambda: engine
    yield TestClient(app)
    app.dependency_overrides.clear()


def signed(client: TestClient, user: str) -> TestClient:
    tok = client.post("/api/auth/login", json=dict(username=user, password=PW)).json()["access_token"]
    return TestClient(app, headers={"Authorization": f"Bearer {tok}"})


def test_priority_and_reasons():
    assert priority(90, 1, 0) == 90 and priority(99, 20, 1e6) == 100 and priority(50, 3, 50_000) == 54.0
    assert top_reasons([[reason("a"), reason("b", 5)], [reason("a")]]) == ["a", "b"]


def test_grouping_is_by_customer_and_time_and_idempotent(engine):
    with engine.begin() as c:
        first = build_cases(c)
        again = build_cases(c)
        rows = c.execute(text("select customer_id, n_alerts, max_risk from cases order by customer_id, first_alert_ts")).all()
    assert first["alerts_assigned"] == 6 and first["cases_created"] == 4 and again["alerts_assigned"] == 0
    assert [(r[0], r[1]) for r in rows] == [("C1", 3), ("C1", 1), ("C2", 1), ("C3", 1)] and rows[0][2] == 90


def test_requires_sign_in(client):
    assert client.get("/api/cases").status_code == 401


def test_queue_is_ranked_and_detail_has_evidence(client):
    c = signed(client, "ana")
    items = c.get("/api/cases").json()["items"]
    assert [i["priority"] for i in items] == sorted((i["priority"] for i in items), reverse=True)
    assert items[0]["customer_id"] == "C1" and items[0]["n_alerts"] == 3 and items[0]["top_reasons"][0] == "Large amount"
    d = c.get(f"/api/cases/{items[0]['case_id']}").json()
    assert len(d["alerts"]) == 3 and d["customer_name"] == "Cust 1"
    flagged = [x for x in d["linked"] if x["entity_id"] == "DX"][0]
    assert flagged["confirmed_fraud"] and flagged["entity_type"] == "device"
    assert {i["customer_id"] for i in c.get("/api/cases?status=all&customer_id=C2").json()["items"]} == {"C2"}
    assert c.get("/api/cases/999999").status_code == 404


def test_decision_rules_and_audit(client, engine):
    ana, sam = signed(client, "ana"), signed(client, "sam")
    cid = ana.get("/api/cases?status=open").json()["items"][-1]["case_id"]
    assert ana.post(f"/api/cases/{cid}/decision", json=dict(decision="dismiss")).status_code == 422      # note required
    assert ana.post(f"/api/cases/{cid}/decision", json=dict(decision="escalate", note="needs senior eyes")).json()["status"] == "escalated"
    assert ana.post(f"/api/cases/{cid}/decision", json=dict(decision="confirm")).status_code == 403     # analyst cannot close it
    assert sam.post(f"/api/cases/{cid}/decision", json=dict(decision="escalate", note="again")).status_code == 409
    done = sam.post(f"/api/cases/{cid}/decision", json=dict(decision="confirm", note="called customer")).json()
    assert done["status"] == "confirmed" and done["decided_at"] and [d["decision"] for d in done["decisions"]] == ["escalate", "confirm"]
    assert ana.post(f"/api/cases/{cid}/decision", json=dict(decision="dismiss", note="late")).status_code == 409
    with engine.connect() as c:
        actions = [r[0] for r in c.execute(text("select action from audit_log where object_id = :i order by audit_id"), {"i": str(cid)})]
    assert actions == ["case.escalate", "case.confirm"]
    s = ana.get("/api/cases/stats").json()
    assert s["confirmed"] == 1 and s["analyst_agreement"] == 1.0 and s["avg_minutes_to_decision"] is not None


def test_new_alert_after_closed_case_opens_a_new_case(client, engine):
    with engine.begin() as c:
        c.execute(text("""insert into transactions (txn_id, ts, customer_id, account_id, channel, amount, status) values ('TNEW','2026-09-02','C3','A3','UPI',5,'approved')"""))
        c.execute(text("""insert into txn_scores (txn_id, customer_id, ts, risk_score, behavior_score, graph_score, model_score, is_alert, model_version, reasons)
            values ('TNEW','C3','2026-09-02',88,0,0,0,true,'v','[]')"""))
        c.execute(text("update cases set status='dismissed' where customer_id='C3'"))
    sam = signed(client, "sam")
    assert sam.post("/api/cases/rebuild").json()["cases_created"] == 1
    assert signed(client, "ana").post("/api/cases/rebuild").status_code == 403


def test_network_shows_shared_device_neighbours(client):
    g = signed(client, "ana").get("/api/network/customers/C1").json()
    ids = {n["id"] for n in g["nodes"]}
    assert {"account:A1", "device:DX", "account:A2", "account:A3"} - ids == {"account:A3"}   # A3 shares nothing with C1
    focus = [n for n in g["nodes"] if n["focus"]]
    assert len(focus) == 1 and focus[0]["id"] == "account:A1"
    assert next(n for n in g["nodes"] if n["id"] == "device:DX")["confirmed_fraud"]
    kinds = {(e["source"], e["target"], e["kind"]) for e in g["edges"]}
    assert ("account:A2", "device:DX", "USED_DEVICE") in kinds and ("account:A1", "account:A2", "PAID") in kinds
    assert signed(client, "ana").get("/api/network/customers/NOPE").status_code == 404
