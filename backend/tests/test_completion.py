"""Triage rings, emerging patterns, privacy masking, admin settings, retraining requests and the rules gap."""
import json
import os
from datetime import datetime, timedelta

import numpy as np
import pytest
from sqlalchemy import text

from app.agents.patterns import CLUSTER_FEATURES, MATCH_FROM, PatternSignals, discover, plain_title
from app.agents.triage import find_rings, ring_bonus
from app.api import privacy
from app.auth.users import save_user
from app.settings import Settings, _postgres_url
from app.detection.features import FEATURES
from app.detection.trainer import queue_run, take_next
from tests.test_cases import PW, client, engine, signed  # noqa: F401  (shared fixtures)

needs_db = pytest.mark.skipif(not os.getenv("TEST_POSTGRES_URL"), reason="set TEST_POSTGRES_URL to run DB tests")


# ---------- no database ----------
def test_rings_link_customers_through_shared_devices_only():
    rows = [(1, "C1", "D1", None), (2, "C2", "D1", "9.9.9.9"), (3, "C3", None, "9.9.9.9"),  # 1-2 share a device, 2-3 an IP
            (4, "C4", "D4", None), (5, "C4", "D4", None)]                                    # one customer's own device: not a ring
    rings = {frozenset(v) for v in find_rings(rows).values()}
    assert rings == {frozenset({1, 2, 3}), frozenset({4}), frozenset({5})}
    assert ring_bonus(1, True) == 0 and ring_bonus(3, False) == 4 and ring_bonus(30, True) == 15


def test_approved_pattern_matches_only_similar_risky_payments():
    centroid = np.zeros(len(CLUSTER_FEATURES))
    sig = dict(features=CLUSTER_FEATURES, center=[0.0] * len(CLUSTER_FEATURES), spread=[1.0] * len(CLUSTER_FEATURES),
               centroid=centroid.tolist(), radius=1.0)
    signals = PatternSignals([dict(pattern_id=7, title="Night card testing", signature=sig)])
    x = np.zeros((3, len(FEATURES)), np.float32)
    x[2, FEATURES.index(CLUSTER_FEATURES[0])] = 4.0  # far away from the pattern
    out = signals.match(x, np.array([MATCH_FROM + 1, MATCH_FROM - 1, MATCH_FROM + 1]))
    assert out == [(7, "Night card testing"), None, None]  # the low-risk twin and the far-away payment do not match
    assert len(PatternSignals([dict(pattern_id=1, title="old", signature={**sig, "features": ["gone"]})])) == 0


def test_plain_title_uses_only_counted_facts():
    f = dict(payments=6, customers=4, first_seen="2026-10-01T00:00:00", last_seen="2026-10-09T00:00:00", average_model_score=21.0,
             shared_reasons=[dict(text="Made in the middle of the night", payments=5)], channels=[dict(value="CARD", payments=6)])
    title, desc = plain_title(f)
    assert title == "CARD: Made in the middle of the night" and "6 payments by 4 customers" in desc


def test_masking_depends_on_role():
    privacy.set_role("analyst")
    assert privacy.mask_phone("98765 43210") == "XXXXXX3210" and privacy.mask_income(50_000) is None
    privacy.set_role("senior_investigator")
    assert privacy.mask_phone("9876543210") == "9876543210" and privacy.mask_income(50_000) == 50_000
    privacy.set_role("analyst")


# ---------- with the test database ----------
@pytest.fixture(scope="module")
def suspicious(engine):  # noqa: F811
    """Two kinds of odd payments that no confirmed fraud explains (night-time card tests, big first-time transfers),
    six of each, spread over six customers. Plus an admin."""
    rng = np.random.default_rng(1)
    with engine.begin() as c:
        save_user(c, "ada", "Ada", "admin", PW)
        for i in range(12):
            cust, t = f"C{4 + i % 6}", datetime(2026, 10, 1, 2) + timedelta(hours=i)
            if i < 6:
                c.execute(text("insert into customers values (:c,'Night Owl',30,'student','Goa','GA',20000,'9111111111')"), {"c": cust})
                c.execute(text("insert into accounts values (:a,:c,'savings','2024-01-01',10000)"), {"a": f"A{4 + i}", "c": cust})
            night = i % 2 == 0
            f = {n: 0.0 for n in FEATURES} | ({"is_night": 1.0, "small_1h": 4.0 + rng.normal(0, .1), "is_foreign": 1.0} if night
                                             else {"payee_new": 1.0, "amt_z": 6.0 + rng.normal(0, .1), "new_payees_24h": 3.0})
            why = "Made in the middle of the night" if night else "First payment to this recipient"
            c.execute(text("""insert into transactions (txn_id, ts, customer_id, account_id, channel, amount, status, country)
                values (:t, :ts, :c, :a, 'CARD', 49, 'approved', 'US')"""), dict(t=f"N{i}", ts=t, c=cust, a=f"A{4 + i % 6}"))
            c.execute(text("""insert into txn_scores (txn_id, customer_id, ts, risk_score, behavior_score, graph_score, model_score, is_alert,
                model_version, reasons, features) values (:t, :c, :ts, 50, 60, 0, 10, false, 'v', cast(:r as jsonb), cast(:f as jsonb))"""),
                      dict(t=f"N{i}", c=cust, ts=t, f=json.dumps(f), r=json.dumps([dict(code="X", text=why, source="model", feature="f", value=1, impact=1)])))
    return engine


@needs_db
def test_discovery_approval_and_signal(client, suspicious):  # noqa: F811
    with suspicious.begin() as c:
        found = discover(c, use_ai=False)
        again = discover(c, use_ai=False)
    assert found["patterns"] >= 1 and again["patterns"] == 0  # payments already in a pattern are not offered twice
    ana, sam = signed(client, "ana"), signed(client, "sam")
    pending = ana.get("/api/patterns").json()
    night = [p for p in pending if p["facts"]["shared_reasons"] and p["facts"]["shared_reasons"][0]["text"] == "Made in the middle of the night"]
    assert len(night) == 1 and night[0]["facts"]["payments"] == 6 and night[0]["facts"]["customers"] == 3
    p = night[0]
    assert len(ana.get(f"/api/patterns/{p['pattern_id']}").json()["payments"]) == p["facts"]["payments"]
    assert ana.post(f"/api/patterns/{p['pattern_id']}/decision", json=dict(decision="approve")).status_code == 403
    assert sam.post(f"/api/patterns/{p['pattern_id']}/decision", json=dict(decision="reject")).status_code == 422  # note needed
    assert sam.post(f"/api/patterns/{p['pattern_id']}/decision", json=dict(decision="approve", note="seen this in the news")).json()["status"] == "approved"
    assert sam.post(f"/api/patterns/{p['pattern_id']}/decision", json=dict(decision="reject", note="changed my mind")).status_code == 409
    with suspicious.connect() as c:
        assert len(PatternSignals.load(c)) == 1  # the live scorer will now use it
        assert c.execute(text("select count(*) from audit_log where action = 'pattern.approve'")).scalar() == 1


@needs_db
def test_customer_details_are_masked_for_analysts(client):  # noqa: F811
    ana, sam = signed(client, "ana").get("/api/customers/C1").json(), signed(client, "sam").get("/api/customers/C1").json()
    assert (ana["phone"], ana["monthly_income"], ana["pii_masked"]) == ("XXXXXX0000", None, True)
    assert (sam["phone"], sam["monthly_income"], sam["pii_masked"]) == ("9000000000", 50000, False)


@needs_db
def test_cases_sharing_a_device_form_a_ring(client, engine):  # noqa: F811
    ana = signed(client, "ana")
    ana.get("/api/cases")  # cases exist from earlier tests
    with engine.begin() as c:
        from app.cases.build import build_cases
        build_cases(c)
    ringed = ana.get("/api/cases", params=dict(status="all", in_ring="true")).json()["items"]
    assert {i["customer_id"] for i in ringed} >= {"C1", "C2"}  # both used device DX
    d = ana.get(f"/api/cases/{ringed[0]['case_id']}").json()
    assert d["ring_size"] >= 2 and any("device DX" in s for r in d["ring"] for s in r["shared"])


@needs_db
def test_admin_settings_and_retraining(client, engine):  # noqa: F811
    ana, ada = signed(client, "ana"), signed(client, "ada")
    assert ana.get("/api/admin/settings").status_code == 403 and ana.post("/api/admin/retrain").status_code == 403
    s = ada.get("/api/admin/settings").json()
    assert s["alert_threshold"] == 60 and s["retrain_schedule"] == "off" and len(s["threshold_table"]["rows"]) == 11
    assert ada.put("/api/admin/settings", json=dict(alert_threshold=95, retrain_schedule="off")).status_code == 422  # out of range
    s = ada.put("/api/admin/settings", json=dict(alert_threshold=70, retrain_schedule="weekly")).json()
    assert (s["alert_threshold"], s["retrain_schedule"]) == (70, "weekly")
    run = ada.post("/api/admin/retrain").json()
    assert run["status"] == "queued" and ada.post("/api/admin/retrain").status_code == 409  # one at a time
    with engine.begin() as c:
        assert take_next(engine) == run["run_id"] and queue_run(c, "button", None) is None  # running counts as busy
        c.execute(text("update training_runs set status = 'done' where run_id = :i"), {"i": run["run_id"]})
        actions = {r[0] for r in c.execute(text("select action from audit_log where action in ('settings.update', 'model.retrain')"))}
    assert actions == {"settings.update", "model.retrain"}
    ada.put("/api/admin/settings", json=dict(alert_threshold=60, retrain_schedule="off"))


@needs_db
def test_hosted_copy_refuses_retraining(client, engine, monkeypatch):  # noqa: F811
    monkeypatch.setattr("app.api.admin.settings", Settings(trainer_enabled=False))
    res = signed(client, "ada").post("/api/admin/retrain")
    assert res.status_code == 409 and "hosted copy" in res.json()["detail"]


@pytest.mark.parametrize("given", ["postgres://u:p@h/d", "postgresql://u:p@h/d", "postgresql+psycopg://u:p@h/d"])
def test_hosting_database_addresses_get_the_driver_name(monkeypatch, given):
    monkeypatch.setenv("POSTGRES_URL", given)
    assert _postgres_url() == "postgresql+psycopg://u:p@h/d"


@needs_db
def test_rules_gap_lists_both_sides(client, engine):  # noqa: F811
    with engine.begin() as c:
        c.execute(text("insert into fraud_confirmations (txn_id, confirmed_at, source) values ('T6', '2026-09-05', 'bank_history') on conflict do nothing"))
        c.execute(text("insert into rule_hits (txn_id, rule_id) values ('T7', 'R01') on conflict do nothing"))
        c.execute(text("insert into fraud_confirmations (txn_id, confirmed_at, source) values ('T7', '2026-09-05', 'bank_history') on conflict do nothing"))
        c.execute(text("update txn_scores set is_alert = false where txn_id = 'T7'"))
    g = signed(client, "ana").get("/api/rules-gap").json()
    assert "T6" in [t["txn_id"] for t in g["trace_only"]["examples"]] and [t["txn_id"] for t in g["rules_only"]["examples"]] == ["T7"]
    assert len(g["rules"]) == 12 and next(r for r in g["rules"] if r["rule_id"] == "R01")["confirmed_fraud"] == 1
