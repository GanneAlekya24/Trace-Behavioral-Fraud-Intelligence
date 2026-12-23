"""Batch pipeline: validate -> Postgres. Bad messages go to a dead-letter queue, never silently dropped."""
import json
import logging
from dataclasses import dataclass

from pydantic import ValidationError

from .mapping import Transaction
from .sinks import TxnSink

log = logging.getLogger("trace.ingest")


@dataclass
class BatchResult:
    ok: int = 0
    bad: int = 0


class IngestPipeline:
    def __init__(self, pg: TxnSink, dlq=None):
        self.pg, self.dlq = pg, dlq  # dlq: callable(bytes, reason)

    def process(self, payloads: list[bytes]) -> BatchResult:
        good: list[Transaction] = []
        res = BatchResult()
        for raw in payloads:
            try:
                good.append(Transaction.model_validate(json.loads(raw)))
            except (ValueError, ValidationError) as e:  # JSON errors and schema errors
                res.bad += 1
                log.warning("rejected message: %s", str(e).splitlines()[0])
                if self.dlq:
                    self.dlq(raw, str(e)[:300])
        self.pg.write(good)  # idempotent, so a batch delivered twice changes nothing
        res.ok = len(good)
        return res
