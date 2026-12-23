"""Kafka/Redpanda consumer. Offsets are committed only after Postgres accepted the batch."""
import json
import logging
import time

from confluent_kafka import Consumer, Producer

from ..settings import settings
from .pipeline import IngestPipeline
from .sinks import PostgresSink

log = logging.getLogger("trace.ingest")


def run(max_messages: int | None = None, idle_timeout: float | None = None, batch_size: int = 500) -> tuple[int, int]:
    consumer = Consumer({"bootstrap.servers": settings.kafka_bootstrap, "group.id": "trace-ingest",
                         "enable.auto.commit": False, "auto.offset.reset": "earliest"})
    producer = Producer({"bootstrap.servers": settings.kafka_bootstrap})

    def dlq(raw: bytes, reason: str) -> None:
        producer.produce(settings.kafka_dlq_topic, value=raw, headers={"error": reason.encode()})

    pipe = IngestPipeline(PostgresSink(), dlq)
    consumer.subscribe([settings.kafka_topic])
    ok = bad = 0
    last_msg = time.time()
    try:
        while max_messages is None or ok + bad < max_messages:
            msgs = [m for m in consumer.consume(batch_size, 1.0) if m.error() is None]
            if not msgs:
                if idle_timeout is not None and time.time() - last_msg > idle_timeout:
                    break
                continue
            last_msg = time.time()
            res = pipe.process([m.value() for m in msgs])
            producer.flush(5)
            consumer.commit(asynchronous=False)  # only now: the data is safely stored
            ok, bad = ok + res.ok, bad + res.bad
            log.info("ingested %d (rejected %d) | total %d", res.ok, res.bad, ok)
    finally:
        consumer.close()
    return ok, bad
