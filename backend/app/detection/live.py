"""Live scoring: every new transaction on the stream gets a score, rule check and reasons within moments."""
import json
import logging
import time
from datetime import datetime, timezone
from typing import Any

import numpy as np
from pydantic import ValidationError
from sqlalchemy import text

from ..agents.patterns import BOOST, PatternSignals
from ..cases.build import build_cases
from ..ingest.mapping import Transaction
from ..settings import settings
from .backfill import EXPLAIN_FROM
from .features import FEATURES, FeatureEngine
from .reasons import explain
from .rules import evaluate_rules
from .scoring import ALERT_AT, ModelBundle
from .store import LiveStore, current_dir, db, load_model, load_transactions
from .tuning import alert_threshold

log = logging.getLogger("trace.live")


def score_rows(txns: list[dict[str, Any]], x: np.ndarray, bundle: ModelBundle, signals: PatternSignals | None = None,
               alert_at: float = ALERT_AT) -> list[dict[str, Any]]:
    """Scores + reasons for rows whose features are already computed. Used by both batch and live paths.

    signals: approved emerging patterns; a matching payment gets BOOST extra risk points and a reason.
    alert_at: the admin's alert threshold (60 unless changed on the Settings page).
    """
    s = bundle.score(x)
    risk = s["risk"].copy()
    matches = signals.match(x, risk) if signals else [None] * len(txns)
    for k, m in enumerate(matches):
        if m:
            risk[k] = min(100.0, risk[k] + BOOST)
    explained = np.flatnonzero(risk >= EXPLAIN_FROM)
    shap = dict(zip(explained.tolist(), bundle.contributions(x[explained]))) if len(explained) else {}
    out = []
    for k, t in enumerate(txns):
        reasons = features = None
        if k in shap:
            f = dict(zip(FEATURES, x[k].tolist()))
            reasons = explain(t, f, dict(zip(FEATURES, shap[k].tolist())))
            features = {n: round(v, 4) for n, v in f.items()}
            if matches[k]:
                pid, title = matches[k]
                reasons.insert(0, dict(code="PATTERN", text=f"Looks like approved emerging pattern #{pid}: {title}", source="pattern",
                                       feature="pattern", value=float(pid), impact=BOOST))
        out.append(dict(txn_id=t["txn_id"], customer_id=t["customer_id"], ts=t["ts"], risk_score=round(float(risk[k]), 2),
                        behavior_score=round(float(s["behavior"][k]), 2), graph_score=round(float(s["graph"][k]), 2),
                        model_score=round(float(s["model"][k]), 2), is_alert=bool(risk[k] >= alert_at),
                        model_version=bundle.version, reasons=reasons, features=features))
    return out


class LiveScorer:
    def __init__(self, bundle: ModelBundle, engine: FeatureEngine, store: LiveStore | None = None):
        self.bundle, self.engine, self.store = bundle, engine, store
        self._confirm_cursor = datetime(1970, 1, 1)
        self.waiting = False  # True while an alert has no case, because its payment is not saved yet
        self.signals: PatternSignals | None = None
        self.alert_at = ALERT_AT

    def refresh_settings(self) -> None:
        """Pick up the admin's alert threshold and newly approved patterns."""
        with self.store.engine.connect() as c:
            self.alert_at = alert_threshold(c)
            self.signals = PatternSignals.load(c)

    def score(self, txns: list[dict[str, Any]]) -> tuple[list[dict], list[dict]]:
        txns = sorted(txns, key=lambda t: (t["ts"], t["txn_id"]))
        x, hits = np.empty((len(txns), len(FEATURES)), np.float32), []
        for k, t in enumerate(txns):
            row = self.engine.process(t)
            x[k] = row
            hits += [dict(txn_id=t["txn_id"], rule_id=r) for r in evaluate_rules(t, dict(zip(FEATURES, row)))]
        return (score_rows(txns, x, self.bundle, self.signals, self.alert_at) if txns else []), hits

    def refresh_confirmations(self) -> None:
        """Pick up fraud that was confirmed since we last looked."""
        for txn_id, at, recorded in self.store.confirmations_since(self._confirm_cursor):
            self.engine.schedule_confirmation(txn_id, at.replace(tzinfo=timezone.utc).timestamp())
            self._confirm_cursor = recorded

    def handle(self, txns: list[dict[str, Any]]) -> int:
        """Score and save, skipping anything already scored (messages can be delivered twice)."""
        unique = {t["txn_id"]: t for t in txns}
        done = self.store.already_scored(list(unique))
        fresh = [t for i, t in unique.items() if i not in done]
        if not fresh:
            return 0
        scores, hits = self.score(fresh)
        profiles = [dict(customer_id=c, profile=self.engine.profile(c)) for c in {t["customer_id"] for t in fresh}]
        self.store.save(scores, hits, profiles)

        if any(s["is_alert"] for s in scores):
            self.make_cases()

        for s in scores:
            if s["is_alert"]:
                log.info("ALERT %s customer=%s risk=%.0f %s", s["txn_id"], s["customer_id"], s["risk_score"],
                         "; ".join(r["text"] for r in (s["reasons"] or [])[:3]))
        return len(fresh)

    def catch_up(self, batch: int = 2000) -> int:
        """After a restart, re-learn transactions that arrived after the saved state, scoring any that were missed."""
        since = datetime.fromtimestamp(self.engine.clock, timezone.utc).replace(tzinfo=None)
        seen = self.engine.links
        missed = [t for t in load_transactions(self.store.engine, "where ts >= :since", since=since) if t["txn_id"] not in seen]
        for i in range(0, len(missed), batch):
            scores, hits = self.score(missed[i:i + batch])
            self.store.save(scores, hits, [])  # existing scores are kept

        if missed:
            self.make_cases()

        return len(missed)

    def make_cases(self) -> None:
        """Group new alerts into cases, so investigators see them without anyone running a command."""
        with self.store.engine.begin() as c:
            done = build_cases(c)
            self.waiting = bool(c.execute(text("""select exists (select 1 from txn_scores s where s.is_alert
                and not exists (select 1 from case_alerts a where a.txn_id = s.txn_id))""")).scalar())
        if done["alerts_assigned"]:
            log.info("cases: %s", done)


def _parse(raw: bytes) -> dict[str, Any] | None:
    try:
        return Transaction.model_validate(json.loads(raw)).pg_row()
    except (ValueError, ValidationError):
        return None  # the ingest consumer already sends bad messages to the dead-letter topic


def wait_for_model(poll: float = 10.0) -> tuple[ModelBundle, FeatureEngine]:
    while True:
        try:
            return load_model()
        except FileNotFoundError as e:
            log.warning("%s (checking again in %.0f s)", e, poll)
            time.sleep(poll)


def start(store: LiveStore) -> LiveScorer:
    bundle, engine = wait_for_model()
    scorer = LiveScorer(bundle, engine, store)
    scorer.refresh_settings()
    scorer.refresh_confirmations()
    log.info("model %s loaded (alert at %.0f, %d approved patterns); caught up on %d transactions",
             bundle.version, scorer.alert_at, len(scorer.signals or []), scorer.catch_up())
    return scorer


def run(idle_timeout: float | None = None) -> int:
    from confluent_kafka import Consumer
    store = LiveStore(db())
    scorer = start(store)
    consumer = Consumer({"bootstrap.servers": settings.kafka_bootstrap, "group.id": "trace-scorer",
                         "enable.auto.commit": False, "auto.offset.reset": "earliest"})
    consumer.subscribe([settings.kafka_topic])
    total, last_msg, last_refresh, last_try = 0, time.time(), time.time(), 0.0
    try:
        while True:
            msgs = [m for m in consumer.consume(500, 0.5) if m.error() is None]
            if time.time() - last_refresh > 10:
                d = current_dir()
                if d is not None and d.name != scorer.bundle.version:  # the trainer saved a new model
                    log.info("new model %s found, switching to it", d.name)
                    scorer = start(store)
                scorer.refresh_settings()
                scorer.refresh_confirmations()
                last_refresh = time.time()
            if scorer.waiting and time.time() - last_try > 1:  # the payment is usually saved within a second
                scorer.make_cases()
                last_try = time.time()
            if not msgs:
                if idle_timeout is not None and time.time() - last_msg > idle_timeout:
                    return total
                continue
            last_msg = time.time()
            total += scorer.handle([t for m in msgs if (t := _parse(m.value()))])
            consumer.commit(asynchronous=False)
    finally:
        consumer.close()