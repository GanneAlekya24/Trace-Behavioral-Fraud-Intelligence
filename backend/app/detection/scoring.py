"""Three independent opinions (behaviour, graph, supervised model) blended into one 0-100 risk score."""
from dataclasses import dataclass, field
from typing import Any

import lightgbm as lgb
import numpy as np
from sklearn.ensemble import IsolationForest

from .features import BEHAVIOR_FEATURES, FEATURES, GRAPH_FEATURES

IDX = {f: i for i, f in enumerate(FEATURES)}
# raw history size and amount are context for the model, not "anomalies"
ANOMALY_FEATURES = [f for f in BEHAVIOR_FEATURES if f not in ("amt_log", "history_n", "account_age_days", "hours_since_last")]
ALERT_AT = 60.0  # the blended score is stretched so the chosen alert threshold always reads as 60


def _col(x: np.ndarray, name: str) -> np.ndarray:
    return x[:, IDX[name]]


def graph_score(x: np.ndarray) -> np.ndarray:
    """Transparent points system (0-100) over network evidence. No training, so it works from day one."""
    c = lambda n: _col(x, n)  # noqa: E731
    hops = c("txn_hops_to_fraud")
    pts = (
        60 * ((c("device_flagged") > 0) | (c("ip_flagged") > 0)) + 60 * (c("recipient_flagged") > 0)
        + 15 * (hops == 1)
        + np.clip(15 * (np.maximum(c("device_accounts"), c("ip_accounts")) - 1), 0, 45)  # shared in this very transaction
        + np.clip(3 * (c("ring_accounts") - 1), 0, 10)                                   # account has shared before
        + np.clip(12 * (c("recipient_shared_device") - 1), 0, 35)
        + 20 * ((c("pass_through") >= .5) & (c("pass_through") <= 1.05) & (c("inflow_24h") > np.log1p(10_000)))
        + np.clip(5 * (c("recipient_senders_7d") - 3), 0, 20)
        + np.clip(100 * c("community_flag_share"), 0, 20))
    return np.clip(pts, 0, 100).astype(float)


@dataclass
class ModelBundle:
    """Everything needed to score: saved as one file so versions can never get mixed up."""
    version: str
    iforest: IsolationForest
    booster: lgb.Booster
    anomaly_ref: np.ndarray                      # sorted training anomaly scores, for percentiles
    weights: dict[str, float] = field(default_factory=lambda: dict(behavior=.2, graph=.2, model=.6))
    raw_threshold: float = 50.0
    meta: dict[str, Any] = field(default_factory=dict)

    def behavior(self, x: np.ndarray) -> np.ndarray:
        """0-100 by rarity: 1-in-10 -> 25, 1-in-100 -> 50, 1-in-1,000 -> 75, 1-in-10,000 -> 100."""
        raw = -self.iforest.score_samples(x[:, [IDX[f] for f in ANOMALY_FEATURES]])
        n = len(self.anomaly_ref)
        rarer = (n - np.searchsorted(self.anomaly_ref, raw, side="left") + 1) / (n + 1)
        return np.clip(-np.log10(rarer) * 25, 0, 100)

    def ml(self, x: np.ndarray) -> np.ndarray:
        return self.booster.predict(x) * 100

    def contributions(self, x: np.ndarray) -> np.ndarray:
        """Exact TreeSHAP values, computed natively by LightGBM (last column is the base value)."""
        return self.booster.predict(x, pred_contrib=True)[:, :-1]

    def blend(self, b: np.ndarray, g: np.ndarray, m: np.ndarray) -> np.ndarray:
        w = self.weights
        return w["behavior"] * b + w["graph"] * g + w["model"] * m

    def rescale(self, raw: np.ndarray) -> np.ndarray:
        return np.interp(raw, [0, self.raw_threshold, 100], [0, ALERT_AT, 100])

    def score(self, x: np.ndarray) -> dict[str, np.ndarray]:
        b, g, m = self.behavior(x), graph_score(x), self.ml(x)
        return dict(behavior=b, graph=g, model=m, risk=self.rescale(self.blend(b, g, m)))


def risk_band(score: float) -> str:
    return "critical" if score >= 85 else "high" if score >= ALERT_AT else "medium" if score >= 35 else "low"


__all__ = ["ModelBundle", "graph_score", "risk_band", "FEATURES", "GRAPH_FEATURES", "ALERT_AT", "IDX"]
