"""Train the detection models exactly as a bank would: using only fraud confirmed by the training date."""
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import product

import lightgbm as lgb
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.metrics import average_precision_score

from .features import FEATURES
from .scoring import ANOMALY_FEATURES, IDX, ModelBundle, graph_score

WARMUP_DAYS = 14      # profiles are still empty
MATURITY_DAYS = 14    # the newest fraud may not be reported yet, so its labels can't be trusted
VALID_DAYS = 21
MIN_WEIGHT = .15      # every signal keeps a say: the model alone can only recognise fraud it has seen before
PARAMS = dict(objective="binary", learning_rate=.04, num_leaves=24, min_data_in_leaf=40, feature_fraction=.7,
              bagging_fraction=.8, bagging_freq=1, lambda_l2=5.0, verbosity=-1, seed=7, num_threads=0,
              deterministic=True, force_row_wise=True)


@dataclass(frozen=True)
class Split:
    train_from: datetime
    valid_from: datetime
    labels_until: datetime
    as_of: datetime  # training date; everything after it is unseen test data

    @classmethod
    def at(cls, first: datetime, as_of: datetime) -> "Split":
        until = as_of - timedelta(days=MATURITY_DAYS)
        return cls(first + timedelta(days=WARMUP_DAYS), until - timedelta(days=VALID_DAYS), until, as_of)


def best_f1_threshold(y: np.ndarray, s: np.ndarray) -> float:
    order = np.argsort(-s, kind="stable")
    tp = np.cumsum(y[order])
    f1 = 2 * tp / (np.arange(1, len(y) + 1) + y.sum())
    f1[:-1][s[order][:-1] == s[order][1:]] = 0  # a threshold cannot split equal scores
    k = int(np.argmax(f1))
    nxt = s[order][k + 1] if k + 1 < len(s) else 0.0
    return float((s[order][k] + nxt) / 2)


def train(x: np.ndarray, ts: np.ndarray, known_fraud: np.ndarray, split: Split, version: str) -> ModelBundle:
    """known_fraud: True where fraud was CONFIRMED on or before split.as_of."""
    d = lambda v: np.datetime64(v)  # noqa: E731
    tr = (ts >= d(split.train_from)) & (ts < d(split.valid_from))
    va = (ts >= d(split.valid_from)) & (ts < d(split.labels_until))
    y = known_fraud.astype(int)
    if y[tr].sum() < 20 or y[va].sum() < 5:
        raise ValueError(f"Not enough confirmed fraud to train (train {y[tr].sum()}, validation {y[va].sum()})")

    cols = [IDX[f] for f in ANOMALY_FEATURES]
    iso = IsolationForest(n_estimators=200, max_samples=4096, random_state=7, n_jobs=-1).fit(x[tr][:, cols])
    ref = np.sort(-iso.score_samples(x[tr][:, cols]))

    booster = lgb.train(PARAMS, lgb.Dataset(x[tr], y[tr], feature_name=FEATURES), 600,
                        valid_sets=[lgb.Dataset(x[va], y[va])], callbacks=[lgb.early_stopping(50, verbose=False)])
    bundle = ModelBundle(version, iso, booster, ref)

    # Choose blend weights on validation data, never on the test period.
    b, g, m = bundle.behavior(x[va]), graph_score(x[va]), bundle.ml(x[va])
    best = (-1.0, None)
    for wb, wg in product(np.arange(MIN_WEIGHT, .51, .05), repeat=2):
        wm = 1 - wb - wg
        if wm < MIN_WEIGHT - 1e-9:
            continue
        ap = average_precision_score(y[va], wb * b + wg * g + wm * m)
        if ap > best[0] + 1e-6:
            best = (ap, dict(behavior=round(float(wb), 2), graph=round(float(wg), 2), model=round(float(wm), 2)))
    bundle.weights = best[1]
    bundle.raw_threshold = best_f1_threshold(y[va], bundle.blend(b, g, m))

    gain = booster.feature_importance("gain")
    bundle.meta = dict(
        version=version, split={k: v.isoformat() for k, v in split.__dict__.items()},
        rows=dict(train=int(tr.sum()), validation=int(va.sum())),
        confirmed_fraud=dict(train=int(y[tr].sum()), validation=int(y[va].sum())),
        trees=booster.best_iteration, weights=bundle.weights, raw_threshold=round(bundle.raw_threshold, 3),
        validation_average_precision=round(best[0], 4),
        top_features={FEATURES[i]: round(float(gain[i] / gain.sum()), 4) for i in np.argsort(-gain)[:15]})
    return bundle
