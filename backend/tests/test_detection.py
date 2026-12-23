from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from app.detection.backfill import customer_reference, run_history, train_on
from app.detection.confirmations import MAX_DELAY_DAYS, MIN_DELAY_DAYS, simulate_confirmations
from app.detection.evaluate import evaluate, to_text
from app.detection.features import FEATURES, NO_PATH, FeatureEngine
from app.detection.live import LiveScorer, score_rows
from app.detection.reasons import T, explain, inr
from app.detection.rules import RULES, evaluate_rules
from app.detection.scoring import ALERT_AT, graph_score, risk_band
from app.detection.train import best_f1_threshold
from app.simulator.config import SimConfig
from app.simulator.generate import generate

T0 = datetime(2026, 6, 1, 12)
REF = {"C1": dict(segment="salaried", monthly_income=60_000, credit_limit=100_000, account_opened=datetime(2020, 1, 1))}
NO_CONFIRMATIONS = pd.DataFrame(dict(txn_id=[], confirmed_at=[]))
_n = iter(range(10**9))


def txn(day: float = 0, **kw) -> dict:
    base = dict(txn_id=f"X{next(_n)}", ts=T0 + timedelta(days=day), customer_id="C1", account_id="A1", channel="UPI", amount=300.0,
                merchant_id=None, merchant_category=None, recipient_account="FRIEND", device_id="PHONE", ip_address="1.1.1.1",
                city="Pune", country="IN", status="approved")
    return {**base, **kw}


def feats(e: FeatureEngine, t: dict) -> dict[str, float]:
    return dict(zip(FEATURES, e.process(t), strict=True))


def warm_engine(days: int = 40) -> FeatureEngine:
    e = FeatureEngine(REF)
    for d in range(days):
        e.process(txn(d, amount=250.0 + 10 * (d % 9)))
    return e


# ---------- behaviour ----------
def test_normal_transaction_looks_normal():
    f = feats(warm_engine(), txn(40))
    assert abs(f["amt_z"]) < 1 and not f["device_new"] and not f["payee_new"] and not f["city_new"]


def test_unusual_transaction_stands_out():
    f = feats(warm_engine(), txn(40.5, channel="INTL", amount=90_000.0, device_id="OTHER", recipient_account=None, country="AE", city="Abroad"))
    assert f["device_new"] and f["country_new"] and f["is_foreign"] and f["is_night"] and f["amt_vs_max"] > 100


def test_first_ever_transaction_is_not_called_new_device():
    f = feats(FeatureEngine(REF), txn())
    assert not f["device_new"] and not f["payee_new"] and not f["city_new"]


def test_declined_payments_do_not_move_the_baseline():
    e = warm_engine()
    e.process(txn(40, amount=500_000.0, status="declined"))
    assert e.cust["C1"].max_amount < 1000
    assert feats(e, txn(40.01))["declines_1h"] == 1


# ---------- graph ----------
def test_confirmed_fraud_only_counts_after_it_is_confirmed():
    e = warm_engine()
    bad = txn(40, recipient_account="MULE", device_id="EVIL", ip_address="9.9.9.9")
    e.process(bad)
    e.schedule_confirmation(bad["txn_id"], (T0 + timedelta(days=45)).replace(tzinfo=timezone.utc).timestamp())
    before = feats(e, txn(44, customer_id="C2", account_id="A2", recipient_account="MULE", device_id="P2", ip_address="2.2.2.2"))
    after = feats(e, txn(46, customer_id="C3", account_id="A3", recipient_account="MULE", device_id="P3", ip_address="3.3.3.3"))
    assert before["recipient_flagged"] == 0 and before["txn_hops_to_fraud"] == NO_PATH
    assert after["recipient_flagged"] == 1 and after["txn_hops_to_fraud"] == 0
    assert feats(e, txn(46.1, customer_id="C4", account_id="A4", device_id="EVIL", ip_address="4.4.4.4"))["device_flagged"] == 1


def test_victims_own_phone_is_never_flagged():
    e = warm_engine()
    paid = txn(40, recipient_account="MULE")  # victim tricked into paying from their own phone
    e.process(paid)
    e.schedule_confirmation(paid["txn_id"], 0)
    f = feats(e, txn(41))
    assert f["device_flagged"] == 0 and f["ip_flagged"] == 0 and "account:MULE" in e.flagged


def test_shared_device_is_counted():
    e = FeatureEngine(REF)
    for k in range(5):
        f = feats(e, txn(k, customer_id=f"C{k}", account_id=f"A{k}", device_id="FARM", ip_address=f"5.5.5.{k}"))
    assert f["device_accounts"] == 5 and f["ring_accounts"] == 5
    assert graph_score(np.array([[f[n] for n in FEATURES]]))[0] >= 45


# ---------- rules, reasons, confirmations, metrics ----------
def test_rules():
    assert 10 <= len(RULES) <= 15 and len({r.rule_id for r in RULES}) == len(RULES)
    quiet = dict.fromkeys(FEATURES, 0.0) | {"account_age_days": 900.0}
    assert evaluate_rules(txn(), quiet) == []
    assert evaluate_rules(txn(amount=150_000.0, channel="NEFT"), quiet) == ["R01"]
    assert "R08" in evaluate_rules(txn(amount=30_000.0), quiet | {"device_new": 1.0})


def test_reasons_are_readable_and_skip_normal_facts():
    assert inr(1234567) == "₹12,34,567" and inr(999) == "₹999" and inr(100000) == "₹1,00,000"
    assert set(T) <= set(FEATURES)
    f = dict.fromkeys(FEATURES, 0.0) | {"device_flagged": 1.0, "account_age_days": 900.0}
    r = explain(txn(), f, {"device_flagged": 2.0, "amt_z": 1.5, "is_night": -3.0})
    assert [x["text"] for x in r] == ["This device was used in confirmed fraud"]  # amt_z is normal, so it is not a reason


def test_confirmations_are_late_incomplete_and_repeatable():
    fraud = pd.DataFrame(dict(txn_id=[f"T{i}" for i in range(2000)], ts=[T0] * 2000))
    a, b = simulate_confirmations(fraud), simulate_confirmations(fraud)
    assert a.equals(b) and .8 < len(a) / 2000 < .9
    delay = (a.confirmed_at - T0).dt.total_seconds() / 86400
    assert delay.min() >= MIN_DELAY_DAYS and delay.max() <= MAX_DELAY_DAYS


def test_evaluation_arithmetic():
    df = pd.DataFrame(dict(amount=[10, 20, 30, 40], risk=[90, 80, 10, 20], n_rules=[0, 1, 1, 0], rule_priority=[0, 1, 2, 0],
                           is_fraud=[True, False, True, False], scenario=["a", "normal", "a", "normal"], campaign_id=["1", "", "2", ""]))
    r = evaluate(df, 60)
    assert (r["trace"]["fraud_caught"], r["trace"]["false_alerts"], r["trace"]["false_positive_rate"]) == (1, 1, .5)
    assert r["overlap"]["trace_only"] == dict(transactions=1, amount=10.0) and r["overlap"]["rules_only"]["transactions"] == 1
    assert "Precision" in to_text(r)


def test_threshold_never_splits_ties():
    y, s = np.array([1, 1, 0, 0]), np.array([.9, .8, .8, .1])
    assert .1 < best_f1_threshold(y, s) < .8


def test_risk_bands():
    assert [risk_band(v) for v in (0, 35, ALERT_AT, 85)] == ["low", "medium", "high", "critical"]


# ---------- whole engine on a small simulated bank ----------
@pytest.fixture(scope="module")
def bank():
    ds = generate(SimConfig(n_customers=900, days=150, seed=11, fraud_scale=4))
    t = ds.transactions
    rows = t.astype(object).where(t.notna(), None).to_dict("records")
    for r in rows:
        r["ts"] = datetime.strptime(r["ts"], "%Y-%m-%d %H:%M:%S")
    fraud = t.loc[ds.ground_truth.is_fraud, ["txn_id", "ts"]]
    ref, conf = customer_reference(ds.customers, ds.accounts), simulate_confirmations(fraud)
    h = run_history(rows, ref, conf)
    return ds, rows, ref, conf, h, train_on(h, conf, "test")


def test_features_never_depend_on_the_future(bank):
    _, rows, ref, conf, h, _ = bank
    cut = len(rows) // 2
    assert np.array_equal(run_history(rows[:cut], ref, conf).x, h.x[:cut])


def test_model_ranks_unseen_fraud_first(bank):
    ds, _, _, _, h, bundle = bank
    test = h.ts >= np.datetime64(bundle.meta["split"]["as_of"])
    y, risk = ds.ground_truth.is_fraud.to_numpy()[test], bundle.score(h.x)["risk"][test]
    assert ((risk >= 0) & (risk <= 100)).all()
    assert y[np.argsort(-risk)[:50]].mean() >= .9
    assert y.mean() < .1  # i.e. the ranking, not the base rate, achieves this


def test_demo_story_is_caught_with_reasons(bank):
    """Small domestic spender on a familiar phone -> large international transfers, new device, fraud-linked payee."""
    _, rows, _, _, h, bundle = bank
    live = LiveScorer(bundle, h.engine)
    cid = next(c for c, s in h.engine.cust.items() if 30 < s.n < 120 and len(s.devices) == 1 and set(s.countries) == {"IN"}
               and "INTL" not in s.amounts and s.max_amount < 20_000)
    account = next(r["account_id"] for r in rows if r["customer_id"] == cid)
    mule = next(n.split(":")[1] for n in h.engine.flagged if n.startswith("account:"))
    start = (rows[-1]["ts"] + timedelta(days=1)).replace(hour=2)
    attack = [txn(customer_id=cid, account_id=account, channel="INTL", amount=90_000.0 + 5_000 * k, recipient_account=mule, device_id="ATTACKER",
                  ip_address="45.1.2.3", city="Abroad", country="AE") | {"ts": start + timedelta(minutes=10 * k)} for k in range(3)]
    scores, hits = live.score(attack)
    assert all(s["is_alert"] for s in scores) and hits
    codes = {r["code"] for s in scores for r in s["reasons"]}
    assert "NEW_DEVICE" in codes and codes & {"FRAUD_RECIPIENT", "LINKED_TO_FRAUD"}


def test_batch_and_live_give_identical_scores(bank):
    _, rows, ref, conf, h, bundle = bank
    cut = 3000
    live = LiveScorer(bundle, run_history(rows[:cut], ref, conf).engine)
    scores, _ = live.score(rows[cut:cut + 200])
    assert [s["risk_score"] for s in scores] == [s["risk_score"] for s in score_rows(rows[cut:cut + 200], h.x[cut:cut + 200], bundle)]
