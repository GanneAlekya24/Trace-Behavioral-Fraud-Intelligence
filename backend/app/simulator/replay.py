"""Live replay: push stored transactions into a stream at an accelerated pace.
Labels are never sent, so detection code cannot peek at the answers."""
import json
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Iterator, Protocol

import pandas as pd


class Sink(Protocol):
    def send(self, record: dict) -> None: ...
    def close(self) -> None: ...


class StdoutSink:
    def send(self, record: dict) -> None:
        sys.stdout.write(json.dumps(record, default=str) + "\n")

    def close(self) -> None:
        sys.stdout.flush()


class JsonlSink:
    def __init__(self, path: str):
        self.f = open(path, "w")

    def send(self, record: dict) -> None:
        self.f.write(json.dumps(record, default=str) + "\n")

    def close(self) -> None:
        self.f.close()


class KafkaSink:
    """Works with Redpanda (Kafka API). Needs `pip install confluent-kafka` (added in Phase 2)."""

    def __init__(self, bootstrap: str, topic: str):
        try:
            from confluent_kafka import Producer
        except ImportError as e:
            raise SystemExit("Kafka sink needs confluent-kafka: pip install confluent-kafka") from e
        self.p, self.topic = Producer({"bootstrap.servers": bootstrap}), topic

    def send(self, record: dict) -> None:
        key, value = record["customer_id"], json.dumps(record, default=str)
        while True:
            try:
                self.p.produce(self.topic, key=key, value=value)
                break
            except BufferError:  # local queue full: we are faster than the broker, so wait for it to drain
                self.p.poll(0.5)
        self.p.poll(0)

    def close(self) -> None:
        unsent = self.p.flush(60)
        if unsent:
            raise RuntimeError(f"{unsent} messages were not delivered to Kafka")


def records(data_dir: str | Path, since: str | None = None) -> Iterator[dict]:
    df = pd.read_csv(Path(data_dir) / "transactions.csv")
    if since:
        df = df[df["ts"] >= since]
    for rec in df.astype(object).where(df.notna(), None).to_dict("records"):
        yield rec


def replay(data_dir: str | Path, sink: Sink, speed: float = 3600.0, limit: int | None = None,
           since: str | None = None) -> int:
    """speed = simulated seconds per real second (3600 = one simulated hour per second; 0 = as fast as possible)."""
    prev: datetime | None = None
    n = 0
    try:
        for rec in records(data_dir, since):
            ts = datetime.strptime(rec["ts"], "%Y-%m-%d %H:%M:%S")
            if speed > 0 and prev is not None:
                time.sleep(max(0.0, (ts - prev).total_seconds() / speed))
            prev = ts
            sink.send(rec)
            n += 1
            if limit and n >= limit:
                break
    finally:
        sink.close()
    return n
