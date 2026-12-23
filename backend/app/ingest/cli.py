"""Usage (from backend/):
  python -m app.ingest.cli load-reference --data ../data
  python -m app.ingest.cli consume --idle 15
  python -m app.ingest.cli stats
"""
import argparse
import logging

from sqlalchemy import create_engine, text

from ..settings import settings


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    p = argparse.ArgumentParser(prog="trace-ingest")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("load-reference")
    r.add_argument("--data", default="../data")
    c = sub.add_parser("consume")
    c.add_argument("--max", type=int)
    c.add_argument("--idle", type=float, help="stop after N seconds with no messages")
    sub.add_parser("stats")
    a = p.parse_args()
    if a.cmd == "load-reference":
        from .reference import load_postgres
        print("postgres:", load_postgres(a.data))
    elif a.cmd == "consume":
        from .consumer import run
        ok, bad = run(a.max, a.idle)
        print(f"done: {ok} ingested, {bad} rejected")
    else:
        with create_engine(settings.postgres_url).connect() as c:
            for t in ("customers", "accounts", "devices", "merchants", "transactions", "truth.txn_labels"):
                print(f"postgres {t}: {c.execute(text(f'select count(*) from {t}')).scalar():,}")


if __name__ == "__main__":
    main()
