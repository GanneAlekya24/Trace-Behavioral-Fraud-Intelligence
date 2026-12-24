"""Admin settings: alert threshold, retraining (button and weekly schedule). Admins only."""
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text

from .. import audit
from ..auth.users import User
from ..detection.store import current_dir
from ..detection.trainer import queue_run
from ..detection.tuning import MAX_THRESHOLD, MIN_THRESHOLD, Schedule, alert_threshold, put_setting, retrain_schedule, threshold_table
from ..settings import settings
from .deps import Conn, at_least, viewer

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(viewer), Depends(at_least("admin"))])
Admin = Annotated[User, Depends(at_least("admin"))]


class TrainingRun(BaseModel):
    run_id: int
    status: str
    reason: str
    requested_by: str | None
    requested_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    version: str | None
    message: str


class AdminSettings(BaseModel):
    alert_threshold: float
    min_threshold: float
    max_threshold: float
    retrain_schedule: Schedule
    model_version: str | None
    threshold_table: dict[str, Any]
    runs: list[TrainingRun]


class SettingsIn(BaseModel):
    alert_threshold: float = Field(ge=MIN_THRESHOLD, le=MAX_THRESHOLD)
    retrain_schedule: Schedule


def _runs(c: Conn) -> list[dict]:
    return [dict(r) for r in c.execute(text("""select r.run_id, r.status, r.reason, u.name as requested_by, r.requested_at,
        r.started_at, r.finished_at, r.version, r.message from training_runs r left join users u on u.user_id = r.requested_by
        order by r.run_id desc limit 10""")).mappings()]


@router.get("/settings", response_model=AdminSettings)
def get_settings(c: Conn) -> dict:
    d = current_dir()
    return dict(alert_threshold=alert_threshold(c), min_threshold=MIN_THRESHOLD, max_threshold=MAX_THRESHOLD,
                retrain_schedule=retrain_schedule(c), model_version=d.name if d else None, threshold_table=threshold_table(c), runs=_runs(c))


@router.put("/settings", response_model=AdminSettings)
def save_settings(body: SettingsIn, c: Conn, user: Admin) -> dict:
    """Takes effect for new payments within about 10 seconds; past alerts are not changed."""
    before = dict(alert_threshold=alert_threshold(c), retrain_schedule=retrain_schedule(c))
    put_setting(c, "alert_threshold", round(body.alert_threshold, 1), user.user_id)
    put_setting(c, "retrain_schedule", body.retrain_schedule, user.user_id)
    audit.record(c, user.user_id, "settings.update", "settings", "detection", before=str(before),
                 alert_threshold=body.alert_threshold, retrain_schedule=body.retrain_schedule)
    c.commit()
    return get_settings(c)


@router.post("/retrain", response_model=TrainingRun)
def retrain(c: Conn, user: Admin) -> dict:
    if not settings.trainer_enabled:
        raise HTTPException(409, "Retraining is not available on this hosted copy. Run TRACE with Docker to retrain.")
    run_id = queue_run(c, "button", user.user_id)
    if run_id is None:
        raise HTTPException(409, "A retraining run is already waiting or running")
    audit.record(c, user.user_id, "model.retrain", "training_run", run_id)
    c.commit()
    return next(r for r in _runs(c) if r["run_id"] == run_id)
