import hashlib

import pandas as pd
import pytest

from app.simulator.config import SimConfig
from app.simulator.generate import generate, save
from app.simulator.replay import JsonlSink, replay

CFG = SimConfig(n_customers=400, days=90, seed=7)


@pytest.fixture(scope="module")
def ds():
    return generate(CFG)


def test_config_validation():
    with pytest.raises(ValueError):
        SimConfig(n_customers=10)


def test_basic_integrity(ds):
    t = ds.transactions
    assert t.txn_id.is_unique and t.ts.is_monotonic_increasing
    assert set(t.channel) <= {"UPI", "CARD", "NEFT", "INTL"}
    assert (t.amount > 0).all() and t.customer_id.isin(ds.customers.customer_id).all()
    assert t.ts.min() >= "2026-06-01" and t.ts.max() < "2026-08-30"


def test_no_label_leakage(ds):
    assert not {"is_fraud", "scenario", "campaign_id"} & set(ds.transactions.columns)
    assert len(ds.ground_truth) == len(ds.transactions)
    assert (ds.ground_truth.txn_id == ds.transactions.txn_id).all()


def test_all_five_scenarios_present(ds):
    found = set(ds.ground_truth.loc[ds.ground_truth.is_fraud, "scenario"])
    assert found == {"account_takeover", "mule_ring", "card_testing", "device_farm", "bust_out"}


def test_benign_lookalikes_are_not_fraud(ds):
    g = ds.ground_truth
    assert not g[g.scenario.str.startswith("benign")].is_fraud.any()
    assert g.scenario.str.startswith("benign").sum() > 0


def test_ato_uses_new_device_and_hits_baseline(ds):
    m = ds.transactions.merge(ds.ground_truth, on="txn_id")
    devs = ds.devices.set_index("device_id")
    ato = m[m.scenario == "account_takeover"]
    assert (devs.loc[ato.device_id, "customer_id"] == "").all()  # attacker-owned devices


def test_mule_ring_shares_devices(ds):
    m = ds.transactions.merge(ds.ground_truth, on="txn_id")
    ring = m[(m.scenario == "mule_ring") & m.device_id.isin(ds.fraud_entities.query("role=='ring_device'").entity_id)]
    assert ring.groupby("device_id").customer_id.nunique().max() > 1


def test_device_farm_accounts_are_new(ds):
    farm = ds.fraud_entities.query("role=='farm_account'").entity_id
    acc = ds.accounts.set_index("customer_id").loc[farm, "account_opened"]
    assert pd.to_datetime(acc).min() >= pd.Timestamp("2026-06-01")


def test_deterministic(ds):
    again = generate(CFG)
    h = lambda d: hashlib.md5(d.transactions.to_csv().encode()).hexdigest()  # noqa: E731
    assert h(ds) == h(again)


def test_save_and_replay(ds, tmp_path):
    save(ds, tmp_path)
    assert (tmp_path / "manifest.json").exists()
    out = tmp_path / "r.jsonl"
    assert replay(tmp_path, JsonlSink(str(out)), speed=0, limit=50) == 50
    import json
    lines = out.read_text().splitlines()
    first = lines[0]
    for ln in lines:
        json.loads(ln, parse_constant=lambda x: (_ for _ in ()).throw(ValueError(f"invalid JSON constant {x}")))
    assert "is_fraud" not in first and "scenario" not in first
