"""Investigation agent: gathers evidence with tools, then writes a short, cited report. It advises; it never decides.

Two steps, to stay inside the free Groq plan's limits:
1. Plan: the AI sees the case number and the list of tools, and picks the ones it needs.
2. Report: TRACE runs those tools against the database and gives the AI their answers. The AI must base every
   evidence point on those answers and name the tools it used. TRACE then removes any transaction id or tool name
   the AI made up, and drops evidence that cites nothing.
"""
import json
import time
from collections.abc import Callable
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from ..settings import settings
from .tools import TOOLS, tool_specs

URL = "https://api.groq.com/openai/v1/chat/completions"
MODEL = settings.groq_model
ALWAYS = "get_case_alerts"  # the case itself is always read
ToolName = Literal["get_case_alerts", "get_customer_profile", "get_transaction_history", "get_network", "get_similar_cases", "get_rule_hits"]
assert set(ToolName.__args__) == set(TOOLS)  # type: ignore[attr-defined]

PLAN = """You help bank fraud investigators. You are about to investigate one case.
Call every tool whose information you need to judge whether the case is fraud. You may call several at once."""

SYSTEM = """You help bank fraud investigators review one case. You are given the answers of the tools that were run.

- State only facts found in the tool answers. If something important is missing, put it under next_steps as something to check.
- For each evidence point, list the tools whose answers support it (sources) and the txn_ids involved (empty list if none).
- Always look for innocent explanations (travel, a new phone, a large planned purchase) and put them under innocent_explanations.
- Use get_similar_cases, if given, to say how investigators decided similar cases before.
- Use short, plain sentences. Amounts are in Indian rupees.
- The case is about the customer_id in get_case_alerts. Other customer ids belong to other cases; never call them this customer.
- Your recommendation is advice. A human investigator makes the decision.
- TRACE never blocks or suspends anything. Next steps are checks an investigator can make, not actions on the account.
- If a tool answer says items were left out for length, mention that the case has more than you saw."""


class EvidencePoint(BaseModel):
    model_config = ConfigDict(extra="forbid")  # the AI must fill in exactly these fields
    text: str
    sources: list[ToolName]
    txn_ids: list[str]


class AiReport(BaseModel):
    """Exactly what the AI must return."""
    model_config = ConfigDict(extra="forbid")
    summary: str
    likely_pattern: Literal["account_takeover", "mule_ring", "card_testing", "device_farm", "bust_out", "other", "unclear"]
    evidence: list[EvidencePoint]
    innocent_explanations: list[str]
    next_steps: list[str]
    recommendation: Literal["confirm", "dismiss", "escalate"]
    confidence: Literal["low", "medium", "high"]


class Report(AiReport):
    """What TRACE saves: the AI's report plus the tools that were actually run."""
    model_config = ConfigDict(extra="ignore")
    tools_used: list[str] = []


class AgentError(Exception):
    """A problem we can explain to the user."""


RunTool = Callable[[str], str]


def investigate(case_id: int, run_tool: RunTool, client: httpx.Client | None = None) -> Report:
    key = settings.groq_api_key.strip()
    if client is None:
        if not key:
            raise AgentError("The AI assistant is not set up. Add GROQ_API_KEY to .env.")
        if key.startswith("xai-"):
            raise AgentError("This is a Grok (xAI) key. TRACE uses Groq, with a q. Get a free key at console.groq.com.")
        client = httpx.Client(timeout=90)
    call = lambda body: _post(client, key, body)  # noqa: E731

    # 1. Plan: which tools does the AI want?
    plan = call(dict(model=MODEL, max_completion_tokens=600, reasoning_effort="low", tools=tool_specs(), tool_choice="auto",
                     messages=[dict(role="system", content=PLAN), dict(role="user", content=f"Investigate case #{case_id}.")]))
    wanted = [t["function"]["name"] for t in (plan["message"].get("tool_calls") or []) if t.get("function", {}).get("name") in TOOLS]
    chosen = [ALWAYS] + [n for n in dict.fromkeys(wanted) if n != ALWAYS]
    if len(chosen) == 1:  # the AI asked for nothing extra: give it the basics
        chosen += ["get_customer_profile", "get_network"]

    # 2. Run the tools, then ask for the report.
    answers = {name: run_tool(name) for name in chosen}
    evidence = json.dumps(dict(case_id=case_id, tool_answers={n: json.loads(a) for n, a in answers.items()}), ensure_ascii=False, separators=(",", ":"))
    choice = call(dict(model=MODEL, max_completion_tokens=3000, reasoning_effort="low",
                       messages=[dict(role="system", content=SYSTEM), dict(role="user", content=evidence)],
                       response_format=dict(type="json_schema", json_schema=dict(name="report", strict=True, schema=AiReport.model_json_schema()))))
    if choice["finish_reason"] != "stop":
        raise AgentError(f"The AI assistant did not finish the report ({choice['finish_reason']}). Try again.")
    try:
        ai = AiReport.model_validate_json(choice["message"]["content"] or "")
    except ValidationError as e:
        raise AgentError("The AI assistant sent an incomplete report. Try again.") from e
    return check_citations(ai, answers)


def check_citations(ai: AiReport, answers: dict[str, str]) -> Report:
    """Keep only transaction ids and tools that really appear in the tool answers; drop evidence that cites no tool."""
    known = set().union(*(_txn_ids(json.loads(a)) for a in answers.values())) if answers else set()
    points = []
    for p in ai.evidence:
        p.sources = [s for s in p.sources if s in answers]
        p.txn_ids = [t for t in p.txn_ids if t in known]
        if p.sources:
            points.append(p)
    return Report(**{**ai.model_dump(), "evidence": [p.model_dump() for p in points]}, tools_used=list(answers))


def _txn_ids(obj: Any) -> set[str]:
    if isinstance(obj, dict):
        out = {obj["txn_id"]} if isinstance(obj.get("txn_id"), str) else set()
        out |= {t for t in obj.get("txn_ids", []) if isinstance(t, str)} if isinstance(obj.get("txn_ids"), list) else set()
        return out.union(*(_txn_ids(v) for v in obj.values()))
    if isinstance(obj, list):
        return set().union(*(_txn_ids(v) for v in obj)) if obj else set()
    return set()


def _post(client: httpx.Client, key: str, body: dict[str, Any]) -> dict[str, Any]:
    """One request to Groq. A short rate-limit pause is waited out once; anything else becomes a clear message."""
    for attempt in range(2):
        try:
            res = client.post(URL, json=body, headers={"Authorization": f"Bearer {key}"})
        except httpx.HTTPError as e:
            raise AgentError("The AI service could not be reached. Check the internet connection.") from e
        wait = _seconds(res.headers.get("retry-after"))
        if res.status_code == 429 and attempt == 0 and wait is not None and wait <= 20:
            time.sleep(wait)
            continue
        if res.status_code != 200:
            raise AgentError(_explain(res))
        return res.json()["choices"][0]
    raise AgentError(_explain(res))


def _seconds(v: str | None) -> float | None:
    try:
        return float(v) if v is not None else None
    except ValueError:
        return None


def _explain(res: httpx.Response) -> str:
    """Turns an error from Groq into something the user can act on."""
    if res.status_code == 401:
        return "The Groq API key was rejected. Check GROQ_API_KEY in .env."
    if res.status_code == 413:
        return "This case is too large for your Groq plan."
    if res.status_code == 429:
        wait = res.headers.get("retry-after")
        return f"The Groq limit was reached. Try again in {wait} seconds." if wait else "The Groq limit was reached. Try again in a minute."
    try:
        detail = res.json()["error"]["message"]
    except (ValueError, KeyError, TypeError):
        detail = res.reason_phrase
    return f"The AI service returned an error ({res.status_code}): {detail}"
