"""Run from backend/:  uvicorn app.api.main:app --reload    then open http://localhost:8000/docs"""
from fastapi import FastAPI, Response
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from . import admin, agents, auth, cases, detection, insights, network, patterns
from .deps import get_engine

app = FastAPI(title="TRACE API", version="0.7.0",
              description="Behavioral fraud intelligence. TRACE advises investigators; it never blocks a transaction.")
app.include_router(auth.router)
app.include_router(detection.router)
app.include_router(cases.router)
app.include_router(network.router)
app.include_router(agents.router)
app.include_router(insights.router)
app.include_router(patterns.router)
app.include_router(admin.router)


@app.get("/health", tags=["system"])
def health(response: Response) -> dict[str, str]:
    try:
        with get_engine().connect() as c:
            c.execute(text("select 1"))
    except SQLAlchemyError:
        response.status_code = 503
        return {"status": "database unavailable"}
    return {"status": "ok"}
