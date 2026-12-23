"""Retraining worker: runs in its own container and waits for work.

Work arrives in the training_runs table: an admin pressed "Retrain now", or the weekly schedule is due.
A run retrains on every decision investigators have made so far (confirmed cases become fraud labels), saves a new
model version in models/, then looks for new emerging patterns. The live scorer notices the new version by itself.
"""
import logging
import time
from datetime import datetime, timedelta

from sqlalchemy import Engine, text

from ..agents.patterns import discover
from .store import current_dir, db
from .tuning import retrain_schedule

log = logging.getLogger("trace.trainer")
WEEK = timedelta(days=7)


def queue_run(c, reason: str, user_id: int | None) -> int | None:
    """Adds a run unless one is already waiting or running. Returns its id, or None if one was already there."""
    busy = c.execute(text("select run_id from training_runs where status in ('queued', 'running') limit 1")).scalar()
    if busy is not None:
        return None
    return c.execute(text("insert into training_runs (reason, requested_by) values (:r, :u) returning run_id"),
                     dict(r=reason, u=user_id)).scalar_one()


def schedule_due(engine: Engine) -> None:
    """With the weekly schedule on, queue a run if the last finished one is a week old (or there is none)."""
    with engine.begin() as c:
        if retrain_schedule(c) != "weekly":
            return
        last = c.execute(text("select max(requested_at) from training_runs where status <> 'failed'")).scalar()
        if last is None or datetime.now() - last >= WEEK:
            if queue_run(c, "schedule", None):
                log.info("weekly retraining queued")


def take_next(engine: Engine) -> int | None:
    with engine.begin() as c:
        run_id = c.execute(text("""select run_id from training_runs where status = 'queued'
            order by requested_at limit 1 for update skip locked""")).scalar()
        if run_id is not None:
            c.execute(text("update training_runs set status = 'running', started_at = clock_timestamp() where run_id = :i"), {"i": run_id})
        return run_id


def finish(engine: Engine, run_id: int, ok: bool, message: str) -> None:
    d = current_dir()
    with engine.begin() as c:
        c.execute(text("""update training_runs set status = :s, finished_at = clock_timestamp(), message = :m,
            version = case when :ok then :v else null end where run_id = :i"""),
                  dict(s="done" if ok else "failed", m=message[:2000], ok=ok, v=d.name if d else None, i=run_id))


def run_one(engine: Engine, run_id: int) -> None:
    from .cli import run_all  # heavy imports, only when there is work
    log.info("training run %s started", run_id)
    try:
        report = run_all(rescore=False)
        with engine.begin() as c:
            found = discover(c)
        summary = report.splitlines()
        finish(engine, run_id, True, f"New patterns found: {found['patterns']}.\n" + "\n".join(summary[:12]))
        log.info("training run %s done", run_id)
    except Exception as e:  # noqa: BLE001  the worker must survive any failure and report it
        log.exception("training run %s failed", run_id)
        finish(engine, run_id, False, f"{type(e).__name__}: {e}")


def work(poll: float = 15.0) -> None:
    engine = db()
    with engine.begin() as c:  # a run that was going when the container stopped will never finish
        c.execute(text("""update training_runs set status = 'failed', finished_at = clock_timestamp(),
            message = 'Stopped before it finished (the trainer restarted).' where status = 'running'"""))
    log.info("trainer ready")
    while True:
        schedule_due(engine)
        run_id = take_next(engine)
        if run_id is None:
            time.sleep(poll)
        else:
            run_one(engine, run_id)
