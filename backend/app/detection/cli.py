"""Usage (from backend/):
  python -m app.detection.cli seed-confirmations   # fraud the bank already knows about (late and incomplete)
  python -m app.detection.cli run                  # profiles + graph + training + scores for all history
  python -m app.detection.cli report               # TRACE vs legacy rules on the unseen test period
  python -m app.detection.cli stream               # score live transactions
  python -m app.detection.cli patterns             # look for emerging patterns now
  python -m app.detection.cli trainer              # wait for retraining requests (the 'trainer' container)
"""
import argparse
import json
import logging
from datetime import datetime

import numpy as np

from .backfill import customer_reference, early_backtest, evaluation_frame, run_history, train_on
from .confirmations import simulate_confirmations
from .evaluate import evaluate, to_text
from ..feedback.history import compare_models
from .live import run as run_live
from .live import score_rows
from ..agents.patterns import PatternSignals
from .scoring import ALERT_AT
from .tuning import alert_threshold
from .store import (ENTITY_COLS, SCORE_COLS, copy_rows, current_dir, db, entity_rows, load_transactions, read, save_model)

log = logging.getLogger("trace.detection")


def seed_confirmations() -> int:
    """Replaces only the simulated bank history; confirmations made by investigators are kept."""
    e = db()
    fraud = read(e, "select t.txn_id, t.ts from transactions t join truth.txn_labels l using (txn_id) where l.is_fraud")
    conf = simulate_confirmations(fraud)
    kept = read(e, "select txn_id, confirmed_at, source from fraud_confirmations where source <> 'bank_history'")
    conf = conf[~conf.txn_id.isin(kept.txn_id)]
    rows = [(r.txn_id, r.confirmed_at.to_pydatetime(), r.source) for df in (kept, conf) for r in df.itertuples(index=False)]
    return copy_rows(e, "fraud_confirmations", ["txn_id", "confirmed_at", "source"], rows)


def run_all(rescore: bool = True) -> str:
    """Train a new model on everything known so far and save it as the current version.

    rescore=True (the first setup) also rewrites the scores of all past payments. The trainer uses
    rescore=False: the new model then only scores new payments, so past alerts and cases stay as they were.
    """
    e = db()
    ref = customer_reference(read(e, "select * from customers"), read(e, "select * from accounts"))
    conf = read(e, "select txn_id, confirmed_at from fraud_confirmations")
    txns = load_transactions(e)
    if len(txns) < 10_000 or conf.empty:
        raise SystemExit("Not enough data. Stream the transactions first, then run seed-confirmations (see README, Phase 3).")
    log.info("loaded %s transactions, %s confirmed frauds", f"{len(txns):,}", f"{len(conf):,}")
    h = run_history(txns, ref, conf)
    bundle = train_on(h, conf, version=datetime.now().strftime("v%Y%m%d-%H%M%S"))
    log.info("model trained: %s", json.dumps({k: bundle.meta[k] for k in ("trees", "weights", "validation_average_precision")}))

    with e.connect() as c:  # approved patterns and the admin's threshold apply to the rescored history too
        signals, alert_at = PatternSignals.load(c), alert_threshold(c)
    scores = score_rows(txns, h.x, bundle, signals, alert_at)
    if rescore:
        copy_rows(e, "txn_scores", SCORE_COLS, (tuple(s[c] for c in SCORE_COLS) for s in scores))
        copy_rows(e, "rule_hits", ["txn_id", "rule_id"], ((t["txn_id"], r) for t, hits in zip(txns, h.rules) for r in hits))
    copy_rows(e, "customer_profiles", ["customer_id", "profile"], ((c, h.engine.profile(c)) for c in h.engine.cust))
    copy_rows(e, "entity_risk", ENTITY_COLS, entity_rows(h.engine))

    truth = read(e, "select * from truth.txn_labels")
    report = evaluate(evaluation_frame(h, np.array([s["risk_score"] for s in scores]), truth, bundle.meta["split"]["as_of"]), ALERT_AT)
    report.update(model_version=bundle.version, test_from=bundle.meta["split"]["as_of"], test_to=txns[-1]["ts"].isoformat(),
                  early_backtest=early_backtest(h, conf, truth, before=bundle.meta["split"]["as_of"]))
    out = save_model(bundle, report, h.engine)
    log.info("saved %s", out)
    return full_text(report)


def full_text(report: dict) -> str:
    out = f"MAIN TEST  {report['test_from'][:10]} to {report['test_to'][:10]}\n{to_text(report)}"
    early = report.get("early_backtest")
    if early:
        out += (f"\n\nEARLY BACKTEST  {early['test_from'][:10]} to {early['test_to'][:10]} "
                f"(little confirmed fraud to learn from yet)\n{to_text(early)}")
    return out


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    p = argparse.ArgumentParser(prog="trace-detect")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("seed-confirmations")
    sub.add_parser("run")
    sub.add_parser("report")
    sub.add_parser("models")
    sub.add_parser("patterns")
    sub.add_parser("trainer")
    s = sub.add_parser("stream")
    s.add_argument("--idle", type=float, help="stop after N seconds with no messages")
    a = p.parse_args()
    if a.cmd == "seed-confirmations":
        print(f"{seed_confirmations():,} confirmed frauds recorded")
    elif a.cmd == "run":
        print(run_all())
    elif a.cmd == "models":
        print(compare_models())
    elif a.cmd == "patterns":
        from ..agents.patterns import discover
        with db().begin() as c:
            print(discover(c))
    elif a.cmd == "trainer":
        from .trainer import work
        work()
    elif a.cmd == "stream":
        print(f"scored {run_live(a.idle):,} new transactions")
    else:
        d = current_dir()
        if d is None:
            raise SystemExit("No trained model yet. Run: python -m app.detection.cli run")
        print(full_text(json.loads((d / "evaluation.json").read_text(encoding="utf-8"))))


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    main()
