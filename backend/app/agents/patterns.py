"""Pattern discovery agent: finds groups of suspicious payments that no known fraud type explains.

1. Candidates: payments TRACE found at least medium risk (35+) that are not confirmed fraud, not in a case an
   investigator already decided, not in an earlier pattern, and that the supervised model does not recognise
   (it learned from confirmed fraud, so a low model score means "not like the fraud we know").
2. HDBSCAN clusters their 47 measurements. Each dense group becomes an "emerging pattern" card.
3. The card lists only facts counted from the payments (shared reasons, channels, countries, amounts). If a Groq
   key is set, the AI writes a short title and description from those facts alone; otherwise plain templates do.
4. An investigator approves or rejects it. Approved patterns become a new detection signal (see `PatternSignals`).
"""
import json
import logging
from collections import Counter
from typing import Any

import httpx
import numpy as np
from pydantic import BaseModel, ConfigDict, ValidationError
from sklearn.cluster import HDBSCAN
from sqlalchemy import Connection, text

from ..detection.features import FEATURES
from ..settings import settings

log = logging.getLogger("trace.patterns")

MODEL_KNOWS = 75.0     # model score at which the model clearly recognises a known fraud type
MIN_CANDIDATES = 12
MIN_GROUP = 5
BOOST = 20.0           # risk points added to a new payment that matches an approved pattern
MATCH_FROM = 35.0      # only payments that are already at least medium risk can match
# Measurements that describe the customer or the graph's size rather than the behaviour itself.
SKIP = {"amt_log", "history_n", "hours_since_last", "pagerank_recipient", "community_size", "recipient_senders", "inflow_24h"}
CLUSTER_FEATURES = [f for f in FEATURES if f not in SKIP]


def candidates(c: Connection) -> list[dict[str, Any]]:
    return [dict(r) for r in c.execute(text("""
        select s.txn_id, s.customer_id, s.ts, s.risk_score, s.model_score, s.features, s.reasons,
               t.amount, t.channel, t.country, t.city, t.merchant_category
        from txn_scores s join transactions t using (txn_id)
        where s.features is not null and s.risk_score >= :m_from and s.model_score < :known
          and not exists (select 1 from fraud_confirmations f where f.txn_id = s.txn_id)
          and not exists (select 1 from pattern_members p where p.txn_id = s.txn_id)
          and not exists (select 1 from case_alerts x join cases k using (case_id)
                          where x.txn_id = s.txn_id and k.status in ('confirmed', 'dismissed'))
        order by s.ts, s.txn_id"""), dict(m_from=MATCH_FROM, known=MODEL_KNOWS)).mappings()]


def _matrix(rows: list[dict]) -> np.ndarray:
    return np.array([[float(r["features"].get(f, 0.0)) for f in CLUSTER_FEATURES] for r in rows], dtype=float)


def _scaler(x: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Median and spread of each measurement; robust to a few extreme payments."""
    center = np.median(x, axis=0)
    spread = np.percentile(x, 75, axis=0) - np.percentile(x, 25, axis=0)
    spread = np.where(spread > 1e-9, spread, np.maximum(np.abs(center), 1.0))
    return center, spread


def scaled(x: np.ndarray, center: np.ndarray, spread: np.ndarray) -> np.ndarray:
    return np.clip((x - center) / spread, -5, 5)


def facts(members: list[dict]) -> dict[str, Any]:
    """What the payments in one group have in common. Every number here is counted, not guessed."""
    n = len(members)
    reasons: Counter[str] = Counter()
    for m in members:
        reasons.update({r["text"].split(" (")[0] for r in (m["reasons"] or [])})
    share = lambda counter: [dict(value=k, payments=v) for k, v in counter.most_common(3)]  # noqa: E731
    amounts = [float(m["amount"]) for m in members]
    return dict(
        payments=n, customers=len({m["customer_id"] for m in members}),
        total_amount=round(sum(amounts), 2), median_amount=round(float(np.median(amounts)), 2),
        first_seen=min(m["ts"] for m in members).isoformat(), last_seen=max(m["ts"] for m in members).isoformat(),
        shared_reasons=[dict(text=t, payments=v) for t, v in reasons.most_common(4) if v >= max(2, n // 3)],
        channels=share(Counter(m["channel"] for m in members)),
        countries=share(Counter(m["country"] or "unknown" for m in members)),
        merchant_categories=share(Counter(m["merchant_category"] for m in members if m["merchant_category"])),
        average_risk=round(float(np.mean([m["risk_score"] for m in members])), 1),
        average_model_score=round(float(np.mean([m["model_score"] for m in members])), 1),
        examples=[m["txn_id"] for m in sorted(members, key=lambda m: -m["risk_score"])[:5]])


def plain_title(f: dict[str, Any]) -> tuple[str, str]:
    """Title and description from the facts alone, used when no AI is available."""
    top = [r["text"] for r in f["shared_reasons"][:2]]
    channel = f["channels"][0]["value"] if f["channels"] else "payments"
    title = f"{channel}: " + (" + ".join(top) if top else "unusual payments the model does not recognise")
    desc = (f"{f['payments']} payments by {f['customers']} customers, {f['first_seen'][:10]} to {f['last_seen'][:10]}. "
            f"Most common signs: {'; '.join(top) or 'none shared'}. The fraud model scored them {f['average_model_score']:.0f}/100 "
            f"on average, so they do not look like fraud it has learned before.")
    return title[:120], desc


class _Naming(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str
    description: str


NAMING_PROMPT = """You name a group of suspicious bank payments for fraud investigators. You get facts as JSON.
Write a title (at most 10 words) and a description (2 or 3 short sentences). Use only the facts given, quote their
numbers exactly, and do not claim the payments are fraud: say what they have in common and why an investigator
might look. Amounts are Indian rupees."""


def ai_title(f: dict[str, Any], client: httpx.Client | None = None) -> tuple[str, str] | None:
    key = settings.groq_api_key.strip()
    if client is None and (not key or key.startswith("xai-")):
        return None
    client = client or httpx.Client(timeout=60)
    body = {k: v for k, v in f.items() if k != "examples"}
    req = dict(model=settings.groq_model, max_completion_tokens=800, reasoning_effort="low",
               messages=[dict(role="system", content=NAMING_PROMPT), dict(role="user", content=json.dumps(body, default=str))],
               response_format=dict(type="json_schema", json_schema=dict(name="pattern", strict=True, schema=_Naming.model_json_schema())))
    try:
        res = client.post("https://api.groq.com/openai/v1/chat/completions", json=req, headers={"Authorization": f"Bearer {key}"})
        res.raise_for_status()
        out = _Naming.model_validate_json(res.json()["choices"][0]["message"]["content"] or "")
    except (httpx.HTTPError, ValidationError, KeyError, ValueError) as e:
        log.warning("AI naming skipped: %s", e)
        return None
    return out.title.strip()[:120], out.description.strip()


def discover(c: Connection, use_ai: bool = True, client: httpx.Client | None = None) -> dict[str, int]:
    """Finds new patterns and saves them as pending cards. Returns how many were looked at and created."""
    rows = candidates(c)
    if len(rows) < MIN_CANDIDATES:
        return dict(candidates=len(rows), patterns=0)
    x = _matrix(rows)
    center, spread = _scaler(x)
    z = scaled(x, center, spread)
    labels = HDBSCAN(min_cluster_size=MIN_GROUP, min_samples=3, copy=True).fit_predict(z)
    created = 0
    for label in sorted(set(labels) - {-1}):
        idx = np.flatnonzero(labels == label)
        members = [rows[i] for i in idx]
        if len({m["customer_id"] for m in members}) < 2:
            continue  # one customer's bad day is a case, not a pattern
        centroid = np.median(z[idx], axis=0)
        dist = np.sqrt(((z[idx] - centroid) ** 2).sum(axis=1))
        f = facts(members)
        title, desc = (use_ai and ai_title(f, client)) or plain_title(f)
        signature = dict(features=CLUSTER_FEATURES, center=center.round(5).tolist(), spread=spread.round(5).tolist(),
                         centroid=centroid.round(4).tolist(), radius=round(float(max(1.0, np.percentile(dist, 90))), 4))
        pid = c.execute(text("""insert into patterns (title, description, facts, signature)
            values (:t, :d, cast(:f as jsonb), cast(:s as jsonb)) returning pattern_id"""),
                        dict(t=title, d=desc, f=json.dumps(f, default=str), s=json.dumps(signature))).scalar_one()
        c.execute(text("insert into pattern_members (pattern_id, txn_id) values (:p, :t)"), [dict(p=pid, t=m["txn_id"]) for m in members])
        created += 1
    return dict(candidates=len(rows), patterns=created)


class PatternSignals:
    """Approved patterns as a detection signal: a new payment that lands inside one gets extra risk and a reason."""

    def __init__(self, patterns: list[dict[str, Any]]):
        self.patterns = []
        for p in patterns:
            s = p["signature"]
            cols = [FEATURES.index(f) for f in s["features"] if f in FEATURES]
            if len(cols) != len(s["features"]):
                continue  # made with different measurements; cannot be compared safely
            self.patterns.append((p["pattern_id"], p["title"], cols, np.array(s["center"]), np.array(s["spread"]),
                                  np.array(s["centroid"]), float(s["radius"])))

    @classmethod
    def load(cls, c: Connection) -> "PatternSignals":
        return cls([dict(r) for r in c.execute(text(
            "select pattern_id, title, signature from patterns where status = 'approved' order by pattern_id")).mappings()])

    def __len__(self) -> int:
        return len(self.patterns)

    def match(self, x: np.ndarray, risk: np.ndarray) -> list[tuple[int, str] | None]:
        """For each row: the first approved pattern it falls inside, or None."""
        out: list[tuple[int, str] | None] = [None] * len(x)
        eligible = np.flatnonzero(risk >= MATCH_FROM)
        for pid, title, cols, center, spread, centroid, radius in self.patterns:
            if not len(eligible):
                break
            z = scaled(x[np.ix_(eligible, cols)].astype(float), center, spread)
            inside = np.sqrt(((z - centroid) ** 2).sum(axis=1)) <= radius
            for k in eligible[inside]:
                if out[k] is None:
                    out[k] = (pid, title)
        return out
