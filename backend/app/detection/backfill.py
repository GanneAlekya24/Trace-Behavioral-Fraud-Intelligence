"""Run history through the engine once: features, model training, scores. Works on plain DataFrames (no database)."""
import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import Any

import numpy as np
import pandas as pd

from .evaluate import evaluate
from .features import FEATURES, FeatureEngine
from .rules import evaluate_rules, rule_priority
from .scoring import ALERT_AT, ModelBundle
from .train import Split, train

log = logging.getLogger("trace.detection")
EXPLAIN_FROM = 35.0  # store reasons and feature values from "medium" risk upwards


def customer_reference(customers: pd.DataFrame, accounts: pd.DataFrame) -> dict[str, dict[str, Any]]:
    m = customers.merge(accounts, on="customer_id")
    opened = pd.to_datetime(m.account_opened, format="mixed")
    return {r.customer_id: dict(segment=r.segment, monthly_income=int(r.monthly_income), credit_limit=int(r.credit_limit or 0),
                                account_opened=o.to_pydatetime()) for r, o in zip(m.itertuples(index=False), opened)}


@dataclass
class History:
    txns: list[dict[str, Any]]
    x: np.ndarray
    rules: list[list[str]]
    engine: FeatureEngine

    @property
    def ts(self) -> np.ndarray:
        return np.array([t["ts"] for t in self.txns], dtype="datetime64[us]")


def run_history(txns: list[dict[str, Any]], reference: dict, confirmations: pd.DataFrame) -> History:
    """txns must be sorted by time. A confirmation only takes effect once the clock passes confirmed_at."""
    engine = FeatureEngine(reference)
    for r in confirmations.itertuples(index=False):
        engine.schedule_confirmation(r.txn_id, pd.Timestamp(r.confirmed_at).tz_localize("UTC").timestamp())
    x, rules = np.empty((len(txns), len(FEATURES)), np.float32), []
    for k, t in enumerate(txns):
        row = engine.process(t)
        x[k] = row
        rules.append(evaluate_rules(t, dict(zip(FEATURES, row))))
        if (k + 1) % 50_000 == 0:
            log.info("features for %s of %s transactions", f"{k + 1:,}", f"{len(txns):,}")
    return History(txns, x, rules, engine)


def train_on(h: History, confirmations: pd.DataFrame, version: str, train_share: float = .75) -> ModelBundle:
    ts = h.ts
    first, last = h.txns[0]["ts"], h.txns[-1]["ts"]
    as_of = (first + timedelta(seconds=(last - first).total_seconds() * train_share)).replace(hour=0, minute=0, second=0, microsecond=0)
    known = set(confirmations.loc[pd.to_datetime(confirmations.confirmed_at) <= as_of, "txn_id"])
    y = np.fromiter((t["txn_id"] in known for t in h.txns), bool, len(h.txns))
    return train(h.x, ts, y, Split.at(first, as_of), version)


def evaluation_frame(h: History, risk: np.ndarray, truth: pd.DataFrame, after: str, before: str | None = None) -> pd.DataFrame:
    df = pd.DataFrame(dict(txn_id=[t["txn_id"] for t in h.txns], amount=[float(t["amount"]) for t in h.txns], risk=risk,
                           n_rules=[len(r) for r in h.rules], rule_priority=[rule_priority(r) for r in h.rules]))
    period = h.ts >= np.datetime64(after)
    if before:
        period &= h.ts < np.datetime64(before)
    return df[period].merge(truth, on="txn_id", how="inner")


def early_backtest(h: History, confirmations: pd.DataFrame, truth: pd.DataFrame, before: str) -> dict[str, Any] | None:
    """Second exam, in an earlier period: what if TRACE had gone live half-way, with few confirmed frauds to learn
    from? It also covers scenarios (mule rings) that are no longer active in the final test period."""
    try:
        bundle = train_on(h, confirmations, "early-backtest", train_share=.5)
    except ValueError as e:  # too little confirmed fraud that early on
        log.warning("early backtest skipped: %s", e)
        return None
    start = bundle.meta["split"]["as_of"]
    report = evaluate(evaluation_frame(h, bundle.score(h.x)["risk"], truth, start, before), ALERT_AT)
    return dict(report, test_from=start, test_to=before, confirmed_fraud_for_training=bundle.meta["confirmed_fraud"])


__all__ = ["ALERT_AT", "EXPLAIN_FROM", "History", "customer_reference", "early_backtest", "evaluation_frame", "run_history", "train_on"]
