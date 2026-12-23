import json
import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

from app.ingest.mapping import Transaction
from app.ingest.pipeline import IngestPipeline
from app.ingest.sinks import PostgresSink
from app.simulator.config import SimConfig
from app.simulator.generate import generate

GOOD = dict(txn_id="T1", ts="2026-06-01 10:00:00", customer_id="C1", account_id="A1", channel="UPI", amount=250.5,
            recipient_account="A2", device_id="D1", ip_address="1.2.3.4", status="approved")


def test_valid_transaction_parses():
    t = Transaction.model_validate(GOOD)
    assert t.ts.year == 2026 and t.merchant_id is None


@pytest.mark.parametrize("patch", [dict(amount=0), dict(amount=-5), dict(channel="CHEQUE"), dict(status="maybe"),
                                   dict(ts="not a date"), dict(txn_id=None)])
def test_invalid_transactions_rejected(patch):
    with pytest.raises(ValueError):
        Transaction.model_validate({**GOOD, **patch})


class Dlq:
    def __init__(self): self.items = []
    def __call__(self, raw, reason): self.items.append((raw, reason))


@pytest.mark.skipif(not os.getenv("TEST_POSTGRES_URL"), reason="set TEST_POSTGRES_URL to run DB tests")
class TestWithPostgres:
    @pytest.fixture(scope="class")
    def url(self):
        url = os.environ["TEST_POSTGRES_URL"]
        cfg = Config(str(Path(__file__).parents[1] / "alembic.ini"))
        cfg.set_main_option("script_location", str(Path(__file__).parents[1] / "alembic"))
        cfg.set_main_option("sqlalchemy.url", url)
        command.downgrade(cfg, "base")
        command.upgrade(cfg, "head")
        return url

    def test_pipeline_is_idempotent_and_uses_dlq(self, url):
        pg, dlq = PostgresSink(url), Dlq()
        msgs = [json.dumps({**GOOD, "txn_id": f"T{i}"}).encode() for i in range(5)] + [b"{bad json", b'{"txn_id":"X"}']
        pipe = IngestPipeline(pg, dlq)
        r1, r2 = pipe.process(msgs), pipe.process(msgs)  # same batch delivered twice (at-least-once)
        assert (r1.ok, r1.bad) == (5, 2) and r2.ok == 5 and len(dlq.items) == 4
        with create_engine(url).connect() as c:
            assert c.execute(text("select count(*) from transactions")).scalar() == 5  # no duplicates

    def test_full_simulated_stream_ingests_cleanly(self, url):
        ds = generate(SimConfig(n_customers=400, days=60, seed=3))
        with create_engine(url).begin() as c:
            c.execute(text("truncate transactions"))
        recs = ds.transactions.astype(object).where(ds.transactions.notna(), None).to_dict("records")
        pipe, total = IngestPipeline(PostgresSink(url), Dlq()), 0
        for i in range(0, len(recs), 500):
            res = pipe.process([json.dumps(r).encode() for r in recs[i:i + 500]])
            assert res.bad == 0
            total += res.ok
        with create_engine(url).connect() as c:
            assert c.execute(text("select count(*) from transactions")).scalar() == len(recs) == total
