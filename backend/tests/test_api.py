import os
from datetime import datetime
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.api.deps import get_engine
from app.api.main import app
from app.auth.users import save_user
from app.detection.live import LiveScorer
from app.detection.store import LiveStore

pytestmark = pytest.mark.skipif(not os.getenv("TEST_POSTGRES_URL"), reason="set TEST_POSTGRES_URL to run DB tests")


PASSWORD = "a-test-password"


def sign_in(client: TestClient, username: str) -> TestClient:
    token = client.post("/api/auth/login", json=dict(username=username, password=PASSWORD)).json()["access_token"]
    client.headers["Authorization"] = f"Bearer {token}"
    return client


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
        c.execute(text("insert into customers values ('C1','Asha Rao',40,'salaried','Pune','MH',50000,'9000000000')"))
        c.execute(text("insert into accounts values ('A1','C1','savings','2020-01-01',0)"))
        for i, risk in enumerate((10, 70, 95)):
            c.execute(text("""insert into transactions (txn_id, ts, customer_id, account_id, channel, amount, status)
                              values (:i, :ts, 'C1', 'A1', 'UPI', 100, 'approved')"""), dict(i=f"T{i}", ts=datetime(2026, 6, 1 + i)))
            c.execute(text("""insert into txn_scores values (:i, 'C1', :ts, :r, 1, 1, 1, :a, 'v1',
                              cast(:why as jsonb), null)"""),
                      dict(why='[{"code":"X","text":"why","source":"model","feature":"f","value":1,"impact":1}]', i=f"T{i}", ts=datetime(2026, 6, 1 + i), r=risk, a=risk >= 60))
        c.execute(text("insert into rule_hits values ('T2','R05'),('T2','R01')"))
        c.execute(text("insert into entity_risk values ('device','D1',true,0,4,1,2,7), ('account','A1',false,3,1,1,0,7)"))
        for username, role in (("analyst", "analyst"), ("senior", "senior_investigator"), ("admin", "admin")):
            save_user(c, username, username.title(), role, PASSWORD)
    return e


@pytest.fixture
def client(engine):
    app.dependency_overrides[get_engine] = lambda: engine
    yield sign_in(TestClient(app), "analyst")
    app.dependency_overrides.clear()


def test_alerts_are_ranked_and_paged(client):
    r = client.get("/api/alerts").json()
    assert r["total"] == 2 and [i["txn_id"] for i in r["items"]] == ["T2", "T1"]
    assert r["items"][0]["score"]["band"] == "critical" and r["items"][0]["rule_hits"] == ["R01", "R05"]
    assert [i["txn_id"] for i in client.get("/api/alerts?limit=1&offset=1").json()["items"]] == ["T1"]
    assert client.get("/api/alerts?since=2026-06-03T00:00:00").json()["total"] == 1


def test_summary_and_details(client):
    s = client.get("/api/summary").json()
    assert (s["transactions"], s["alerts"], s["critical_alerts"], s["rule_alerts"]) == (3, 2, 1, 1)
    assert client.get("/api/transactions/T0").json()["score"]["band"] == "low"
    assert client.get("/api/customers/C1").json()["alerts"] == 2
    assert client.get("/api/customers/C1/transactions").json()["total"] == 3
    d = client.get("/api/entities/device/D1").json()
    assert d["confirmed_fraud"] and d["community_accounts"] == 1 and d["community_confirmed"] == 1
    assert client.get("/api/entities/account/A1").json()["hops_to_fraud"] is None
    assert len(client.get("/api/rules").json()) == 12


@pytest.mark.parametrize("path,code", [("/api/transactions/NOPE", 404), ("/api/customers/NOPE", 404), ("/api/entities/ip/1.1.1.1", 404),
                                       ("/api/entities/planet/x", 422), ("/api/alerts?limit=9999", 422), ("/api/alerts?min_score=-1", 422),
                                       ("/api/customers/NOPE/transactions", 404)])
def test_bad_requests(client, path, code):
    assert client.get(path).status_code == code


def test_live_scorer_ignores_duplicate_messages(engine):
    class Engine:
        def profile(self, c): return {"transactions": 1}

    s = LiveScorer(None, Engine(), LiveStore(engine))
    calls = []

    def fake(txns):
        calls.append(len(txns))
        return [dict(txn_id=t["txn_id"], customer_id="C1", ts=t["ts"], risk_score=5, behavior_score=1, graph_score=1, model_score=1,
                     is_alert=False, model_version="v1", reasons=None, features=None) for t in txns], []

    s.score = fake
    t = dict(txn_id="LIVE1", customer_id="C1", ts=datetime(2026, 6, 9))
    assert s.handle([t, t]) == 1 and s.handle([t]) == 0 and calls == [1]
    with engine.connect() as c:
        assert c.execute(text("select profile->>'transactions' from customer_profiles where customer_id='C1'")).scalar() == "1"
