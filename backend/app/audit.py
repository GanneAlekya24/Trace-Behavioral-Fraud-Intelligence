"""One place to record who did what. Rows are only ever added, never edited."""
import json
from typing import Any

from sqlalchemy import Connection, text


def record(c: Connection, user_id: int | None, action: str, object_type: str, object_id: Any, **details: Any) -> None:
    c.execute(text("insert into audit_log (user_id, action, object_type, object_id, details) values (:u, :a, :t, :i, cast(:d as jsonb))"),
              dict(u=user_id, a=action, t=object_type, i=str(object_id), d=json.dumps(details, default=str)))
