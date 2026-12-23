"""Admin settings that change detection: the alert threshold and the retraining schedule.

Stored in the app_settings table, so the API, the live scorer and the trainer all see the same values.
"""
import json
from typing import Any, Literal

import numpy as np
from sqlalchemy import Connection, text

from .scoring import ALERT_AT

MIN_THRESHOLD, MAX_THRESHOLD = 40.0, 90.0
Schedule = Literal["off", "weekly"]


def get_setting(c: Connection, key: str, default: Any) -> Any:
    v = c.execute(text("select value from app_settings where key = :k"), {"k": key}).scalar()
    return default if v is None else v


def put_setting(c: Connection, key: str, value: Any, user_id: int | None) -> None:
    c.execute(text("""insert into app_settings (key, value, updated_by) values (:k, cast(:v as jsonb), :u)
        on conflict (key) do update set value = excluded.value, updated_by = excluded.updated_by, updated_at = clock_timestamp()"""),
              dict(k=key, v=json.dumps(value), u=user_id))


def alert_threshold(c: Connection) -> float:
    v = float(get_setting(c, "alert_threshold", ALERT_AT))
    return min(MAX_THRESHOLD, max(MIN_THRESHOLD, v))


def retrain_schedule(c: Connection) -> Schedule:
    v = get_setting(c, "retrain_schedule", "off")
    return v if v in ("off", "weekly") else "off"


def threshold_table(c: Connection, steps: tuple[float, ...] = (40, 45, 50, 55, 60, 65, 70, 75, 80, 85, 90)) -> dict[str, Any]:
    """What each threshold would have meant on the unseen test period: alerts, fraud caught, false alerts.

    Uses only confirmed fraud (what the bank knows), never the simulator's answer key, and only payments
    after the model's training date, so the numbers are honest for the model in use.
    """
    from .store import current_dir  # here to keep this module light for the API
    d = current_dir()
    since = json.loads((d / "metadata.json").read_text(encoding="utf-8"))["split"]["as_of"] if d else None
    rows = c.execute(text("""select s.risk_score, (f.txn_id is not null) as fraud from txn_scores s
        left join fraud_confirmations f using (txn_id) where (cast(:since as timestamp) is null or s.ts >= cast(:since as timestamp))
          and s.risk_score >= :lo"""), dict(since=since, lo=min(steps))).all()
    risk = np.array([r[0] for r in rows], dtype=float)
    fraud = np.array([r[1] for r in rows], dtype=bool)
    total_fraud = int(c.execute(text("""select count(*) from fraud_confirmations f join txn_scores s using (txn_id)
        where cast(:since as timestamp) is null or s.ts >= cast(:since as timestamp)"""), dict(since=since)).scalar_one())
    out = []
    for t in steps:
        hit = risk >= t
        alerts, caught = int(hit.sum()), int((hit & fraud).sum())
        out.append(dict(threshold=t, alerts=alerts, fraud_caught=caught, false_alerts=alerts - caught,
                        precision=round(caught / alerts, 4) if alerts else None,
                        share_of_fraud_caught=round(caught / total_fraud, 4) if total_fraud else None))
    return dict(since=since, confirmed_fraud=total_fraud, rows=out)
