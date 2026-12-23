"""AI investigation report for a case. Created only when an investigator asks for it."""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import text

from .. import audit
from ..agents import tools
from ..agents.investigate import MODEL, AgentError, Report, investigate
from .deps import Conn, CurrentUser, viewer

router = APIRouter(prefix="/api/cases", tags=["agents"], dependencies=[Depends(viewer)])


class ReportOut(BaseModel):
    report: Report
    model: str
    created_at: datetime


@router.get("/{case_id}/report", response_model=ReportOut | None)
def get_report(case_id: int, c: Conn) -> dict | None:
    r = c.execute(text("select report, model, created_at from case_reports where case_id = :i"), {"i": case_id}).mappings().first()
    if r is None:
        return None
    report = dict(r["report"])  # reports saved before the agent used tools have no sources
    report["evidence"] = [{"sources": [], **e} for e in report.get("evidence", [])]
    return {**r, "report": report}


@router.post("/{case_id}/report", response_model=ReportOut)
def create_report(case_id: int, c: Conn, user: CurrentUser) -> dict | None:
    if c.execute(text("select 1 from cases where case_id = :i"), {"i": case_id}).first() is None:
        raise HTTPException(404, "Case not found")
    c.commit()

    def run_tool(name: str) -> str:
        out = tools.run_tool(c, name, case_id)
        c.commit()  # do not keep a database transaction open while we wait for the AI
        return out

    try:
        report = investigate(case_id, run_tool)
    except AgentError as e:
        raise HTTPException(503, str(e)) from e
    c.execute(text("""insert into case_reports (case_id, report, model) values (:i, cast(:r as jsonb), :m)
        on conflict (case_id) do update set report = excluded.report, model = excluded.model, created_at = clock_timestamp()"""),
              dict(i=case_id, r=report.model_dump_json(), m=MODEL))
    audit.record(c, user.user_id, "case.report", "case", case_id, model=MODEL, recommendation=report.recommendation,
                 tools=", ".join(report.tools_used))
    c.commit()
    return get_report(case_id, c)
