"""Usage (run from backend/):
  python -m app.simulator.cli generate --out ../data
  python -m app.simulator.cli replay --data ../data --sink stdout --speed 0 --limit 5
For a live demo (run from the project folder while TRACE is running):
  docker compose exec api python -m app.simulator.cli attack
  docker compose exec api python -m app.simulator.cli attack --kind card_testing     # or: normal
  docker compose exec api python -m app.simulator.cli clear-demo
"""
import argparse

from sqlalchemy import create_engine

from ..settings import settings
from . import attack
from .config import SimConfig
from .generate import generate, save
from .replay import JsonlSink, KafkaSink, StdoutSink, replay


def main() -> None:
    p = argparse.ArgumentParser(prog="trace-sim")
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate", help="batch-generate the dataset")
    g.add_argument("--out", default="../data")
    g.add_argument("--customers", type=int, default=5000)
    g.add_argument("--days", type=int, default=180)
    g.add_argument("--seed", type=int, default=42)
    g.add_argument("--fraud-scale", type=float, default=1.0)
    r = sub.add_parser("replay", help="stream transactions live")
    r.add_argument("--data", default="../data")
    r.add_argument("--sink", choices=["stdout", "jsonl", "kafka"], default="stdout")
    r.add_argument("--speed", type=float, default=3600.0, help="sim seconds per real second; 0 = no delay")
    r.add_argument("--limit", type=int)
    r.add_argument("--since", help="only replay txns at/after e.g. '2026-10-01'")
    r.add_argument("--file", default="replay.jsonl")
    k = sub.add_parser("attack", help="send new payments through the live stream")
    k.add_argument("--kind", choices=["account_takeover", "card_testing", "normal"], default="account_takeover")
    sub.add_parser("clear-demo", help="remove everything the attack command added")
    a = p.parse_args()
    if a.cmd in ("attack", "clear-demo"):
        with create_engine(settings.postgres_url).begin() as c:
            if a.cmd == "clear-demo":
                print(f"Removed {attack.remove_all(c)} demo payments and their cases.")
                return
            rows = attack.send(c, a.kind)
        print(f"Sent {len(rows)} payment(s) for customer {rows[0]['customer_id']}, total Rs {sum(r['amount'] for r in rows):,.0f}.")
        print("This everyday payment should not raise an alert." if a.kind == "normal" else "Watch the website: a new case should appear within a few seconds.")
        return
    if a.cmd == "generate":
        ds = generate(SimConfig(n_customers=a.customers, days=a.days, seed=a.seed, fraud_scale=a.fraud_scale))
        save(ds, a.out)
        print(__import__("json").dumps(ds.manifest, indent=2))
    else:
        sink = {"stdout": StdoutSink, "jsonl": lambda: JsonlSink(a.file),
                "kafka": lambda: KafkaSink(settings.kafka_bootstrap, settings.kafka_topic)}[a.sink]()
        print(f"replayed {replay(a.data, sink, a.speed, a.limit, a.since)} transactions", file=__import__("sys").stderr)


if __name__ == "__main__":
    main()
