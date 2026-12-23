"""All database and file access for detection."""
import json
from pathlib import Path
from typing import Any, Iterable

import joblib
import numpy as np
import pandas as pd
from psycopg.types.json import Jsonb
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy import MetaData, Table

from ..settings import settings
from .features import FeatureEngine
from .scoring import ModelBundle

TXN_COLS = ["txn_id", "ts", "customer_id", "account_id", "channel", "amount", "merchant_id", "merchant_category",
            "recipient_account", "device_id", "ip_address", "city", "country", "status"]
_TXN_SQL = f"select {', '.join(TXN_COLS)} from transactions"
SCORE_COLS = ["txn_id", "customer_id", "ts", "risk_score", "behavior_score", "graph_score", "model_score", "is_alert",
              "model_version", "reasons", "features"]


def db(url: str | None = None) -> Engine:
    return create_engine(url or settings.postgres_url, pool_pre_ping=True)


def load_transactions(engine: Engine, where: str = "", **params: Any) -> list[dict[str, Any]]:
    """Time-ordered. Never joins the truth schema. `where` is code-supplied SQL; values go through params."""
    with engine.connect() as c:
        rows = c.execute(text(f"{_TXN_SQL} {where} order by ts, txn_id"), params).mappings()
        return [{**r, "amount": float(r["amount"])} for r in rows]


def read(engine: Engine, sql: str, **params: Any) -> pd.DataFrame:
    with engine.connect() as c:
        return pd.read_sql(text(sql), c, params=params)


def copy_rows(engine: Engine, table: str, cols: list[str], rows: Iterable[tuple], replace: bool = True) -> int:
    """Bulk load in one transaction, so readers never see a half-filled table."""
    raw, n = engine.raw_connection(), 0
    try:
        with raw.cursor() as cur:
            if replace:
                cur.execute(f"DELETE FROM {table}")
            with cur.copy(f"COPY {table} ({','.join(cols)}) FROM STDIN") as cp:
                for r in rows:
                    cp.write_row([Jsonb(v) if isinstance(v, (dict, list)) else v for v in r])
                    n += 1
        raw.commit()
    except Exception:
        raw.rollback()
        raise
    finally:
        raw.close()
    return n


class LiveStore:
    """Small idempotent writes used by the live scorer."""

    def __init__(self, engine: Engine):
        self.engine, md = engine, MetaData()
        self.scores, self.hits, self.profiles = (Table(n, md, autoload_with=engine) for n in ("txn_scores", "rule_hits", "customer_profiles"))

    def already_scored(self, ids: list[str]) -> set[str]:
        with self.engine.connect() as c:
            return set(c.execute(text("select txn_id from txn_scores where txn_id = any(:ids)"), {"ids": ids}).scalars())

    def confirmations_since(self, since: Any) -> list[tuple[str, Any, Any]]:
        with self.engine.connect() as c:
            return [tuple(r) for r in c.execute(text(
                "select txn_id, confirmed_at, recorded_at from fraud_confirmations where recorded_at > :s order by recorded_at"), {"s": since})]

    def save(self, scores: list[dict], hits: list[dict], profiles: list[dict]) -> None:
        with self.engine.begin() as c:
            if scores:
                c.execute(insert(self.scores).on_conflict_do_nothing(), scores)
            if hits:
                c.execute(insert(self.hits).on_conflict_do_nothing(), hits)
            if profiles:
                st = insert(self.profiles)
                c.execute(st.on_conflict_do_update(index_elements=["customer_id"], set_=dict(
                    profile=st.excluded.profile, updated_at=text("now()"))), profiles)


# ---------- model files ----------
def models_dir() -> Path:
    return Path(settings.models_dir)


def save_model(bundle: ModelBundle, evaluation: dict[str, Any], state: FeatureEngine) -> Path:
    out = models_dir() / bundle.version
    out.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, out / "bundle.joblib", compress=3)
    joblib.dump(state, out / "engine.joblib", compress=1)
    (out / "metadata.json").write_text(json.dumps(bundle.meta, indent=2), encoding="utf-8")
    (out / "evaluation.json").write_text(json.dumps(evaluation, indent=2), encoding="utf-8")
    (models_dir() / "CURRENT").write_text(bundle.version)  # written last: marks the version as complete
    return out


def current_dir() -> Path | None:
    marker = models_dir() / "CURRENT"
    return models_dir() / marker.read_text().strip() if marker.exists() else None


def load_model() -> tuple[ModelBundle, FeatureEngine]:
    """These files are Python pickles: only ever load ones this project created."""
    d = current_dir()
    if d is None:
        raise FileNotFoundError("No trained model yet. Run: python -m app.detection.cli run")
    return joblib.load(d / "bundle.joblib"), joblib.load(d / "engine.joblib")


# ---------- entity risk ----------
ENTITY_COLS = ["entity_type", "entity_id", "confirmed_fraud", "hops_to_fraud", "linked_accounts", "pagerank", "fraud_rank", "community_id"]


def entity_rows(e: FeatureEngine) -> list[tuple]:
    s, out = e.snapshot, []
    for node, links in e.adj.items():
        kind, _, ident = node.partition(":")
        linked = len(e.users[node]) if node in e.users else sum(n.startswith("account:") for n in links)
        out.append((kind, ident, node in e.flagged, e._hops([node]), linked, round(float(s.pagerank.get(node, 0)), 4),
                    round(float(s.fraud_rank.get(node, 0)), 4), s.community.get(node)))
    return out


def native(v: Any) -> Any:
    return v.item() if isinstance(v, np.generic) else v
