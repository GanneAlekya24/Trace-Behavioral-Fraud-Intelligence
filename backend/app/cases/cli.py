"""Usage (from backend/):
  python -m app.cases.cli build     # group alerts that are not in a case yet into ranked cases
"""
import argparse
import json

from sqlalchemy import create_engine

from ..settings import settings
from .build import build_cases


def main() -> None:
    p = argparse.ArgumentParser(prog="trace-cases")
    p.add_subparsers(dest="cmd", required=True).add_parser("build")
    p.parse_args()
    with create_engine(settings.postgres_url).begin() as c:
        print(json.dumps(build_cases(c)))


if __name__ == "__main__":
    main()
