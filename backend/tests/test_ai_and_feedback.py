"""AI report (with a fake Groq, so tests are free and offline), automatic cases, and learning from decisions."""
import json
import os
from datetime import datetime
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import text

from app.agents.investigate import AgentError, investigate
from app.agents.tools import fit
from app.api import agents
from app.cases.build import build_cases
from app.detection.live import LiveScorer
from app.detection.store import LiveStore
from tests.test_cases import client, engine, signed  # noqa: F401  (shared fixtures)

needs_db = pytest.mark.skipif(not os.getenv("TEST_POSTGRES_URL"), reason="set TEST_POSTGRES_URL to run DB tests")


class FakeGroq:
    """Answers like Groq, without the internet: first a plan (tool calls), then the report."""
    def __init__(self, finish_reason="stop", status=200, headers=None, wants=("get_network", "drop_tables")):
        self.finish_reason, self.status, self.headers, self.wants, self.sent = finish_reason, status, headers, wants, []
        self.client = httpx.Client(transport=httpx.MockTransport(self._answer))

    def _answer(self, request):
        body = json.loads(request.content)
        self.sent.append(request.content.decode())
        if self.status != 200:
            return httpx.Response(self.status, json=dict(error=dict(message="no")), headers=self.headers)
        if "tools" in body:  # step 1: the plan
            calls = [dict(id=str(k), type="function", function=dict(name=n, arguments="{}")) for k, n in enumerate(self.wants)]
            return httpx.Response(200, json=dict(choices=[dict(finish_reason="tool_calls", message=dict(content=None, tool_calls=calls))]))
        answers = json.loads(body["messages"][1]["content"])["tool_answers"]
        first = answers["get_case_alerts"]["alerts"][0]["txn_id"]
        report = dict(summary="s", likely_pattern="unclear", innocent_explanations=[], next_steps=["Call the customer"],
                      recommendation="escalate", confidence="low", evidence=[
                          dict(text="e", sources=["get_case_alerts", "get_rule_hits"], txn_ids=[first, "INVENTED"]),
                          dict(text="cites only a tool that was never run", sources=["get_rule_hits"], txn_ids=[])])
        return httpx.Response(200, json=dict(choices=[dict(finish_reason=self.finish_reason, message=dict(content=json.dumps(report)))]))


def fake_tools(name: str) -> str:
    return json.dumps(dict(alerts=[dict(txn_id="T1")]) if name == "get_case_alerts" else dict(linked_entities=[]))


def test_agent_runs_chosen_tools_and_only_cites_real_evidence():
    fake, ran = FakeGroq(), []
    report = investigate(7, lambda n: (ran.append(n), fake_tools(n))[1], fake.client)
    assert ran == ["get_case_alerts", "get_network"]                    # the unknown tool was ignored, the case always read
    assert report.tools_used == ran and len(report.evidence) == 1       # evidence citing an unrun tool is dropped
    assert report.evidence[0].txn_ids == ["T1"] and report.evidence[0].sources == ["get_case_alerts"]


def test_agent_gets_basics_when_it_asks_for_nothing():
    ran = []
    investigate(7, lambda n: (ran.append(n), fake_tools(n))[1], FakeGroq(wants=()).client)
    assert ran == ["get_case_alerts", "get_customer_profile", "get_network"]


def test_problems_are_explained():
    for fake, words in ((FakeGroq("length"), "did not finish"), (FakeGroq(status=401), "rejected"), (FakeGroq(status=429, headers={"retry-after": "30"}), "30 seconds")):
        with pytest.raises(AgentError, match=words):
            investigate(7, fake_tools, fake.client)


def test_long_tool_answers_drop_whole_items():
    out = fit(dict(alerts=[dict(txn_id=f"T{i}", note="x" * 200) for i in range(50)], case=dict(case_id=1)), limit=1000)
    body = json.loads(out)  # still valid JSON
    assert len(out) <= 1000 and body["case"] == {"case_id": 1} and len(body["alerts"]) + body["items_left_out_for_length"] == 50


@needs_db
def test_report_is_saved_and_leaves_out_the_name(client, engine, monkeypatch):  # noqa: F811
    with engine.begin() as c:
        build_cases(c)
    ana, fake = signed(client, "ana"), FakeGroq(wants=("get_customer_profile", "get_transaction_history", "get_network", "get_similar_cases", "get_rule_hits"))
    cid = ana.get("/api/cases").json()["items"][0]["case_id"]
    assert client.post(f"/api/cases/{cid}/report").status_code == 401
    assert ana.get(f"/api/cases/{cid}/report").json() is None
    monkeypatch.setattr(agents, "investigate", lambda case_id, run_tool: investigate(case_id, run_tool, fake.client))
    assert ana.post(f"/api/cases/{cid}/report").status_code == 200
    saved = ana.get(f"/api/cases/{cid}/report").json()["report"]
    assert saved["recommendation"] == "escalate" and len(saved["tools_used"]) == 6  # every tool really ran against the database
    sent = "".join(fake.sent)
    assert "Cust 1" not in sent and "9000000000" not in sent and ana.get(f"/api/cases/{cid}").json()["status"] == "open"  # advice changes nothing
    assert ana.post("/api/cases/999999/report").status_code == 404


@needs_db
def test_confirming_a_case_labels_its_alerts(client, engine):  # noqa: F811
    ana = signed(client, "ana")
    case = ana.get("/api/cases").json()["items"][0]
    assert ana.post(f"/api/cases/{case['case_id']}/decision", json=dict(decision="confirm")).status_code == 200
    with engine.connect() as c:
        n = c.execute(text("select count(*) from fraud_confirmations where source = 'investigator'")).scalar()
    assert n == case["n_alerts"]


@needs_db
def test_live_alert_becomes_a_case(engine):  # noqa: F811
    t = dict(txn_id="LIVE1", customer_id="C2", ts=datetime(2026, 11, 30))
    with engine.begin() as c:
        before = c.execute(text("select count(*) from cases")).scalar()
        c.execute(text("""insert into transactions (txn_id, ts, customer_id, account_id, channel, amount, status)
            values ('LIVE1', '2026-11-30', 'C2', 'A2', 'UPI', 900, 'approved')"""))
    s = LiveScorer(None, SimpleNamespace(profile=lambda cid: {}), LiveStore(engine))
    s.score = lambda txns: ([dict(**t, risk_score=91, behavior_score=1, graph_score=1, model_score=1, is_alert=True,
                                  model_version="v", reasons=[], features={})], [])
    assert s.handle([t]) == 1 and s.handle([t]) == 0  # delivered twice, counted once
    with engine.connect() as c:
        assert c.execute(text("select count(*) from cases")).scalar() == before + 1
