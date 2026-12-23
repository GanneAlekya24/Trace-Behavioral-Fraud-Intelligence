"""Usage (from backend/):
  python -m app.auth.cli seed-demo                                  # one user per role; password from DEMO_PASSWORD in .env
  python -m app.auth.cli create-user asha --name "Asha Rao" --role analyst     # asks for the password
"""
import argparse
import getpass
import os

from sqlalchemy import create_engine

from ..settings import settings
from .users import RANK, save_user

DEMO = (("analyst", "Asha Rao", "analyst"), ("senior", "Vikram Nair", "senior_investigator"), ("admin", "Meera Iyer", "admin"))


def main() -> None:
    p = argparse.ArgumentParser(prog="trace-auth")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("seed-demo")
    u = sub.add_parser("create-user")
    u.add_argument("username")
    u.add_argument("--name", required=True)
    u.add_argument("--role", choices=list(RANK), required=True)
    a = p.parse_args()
    if a.cmd == "seed-demo":
        password, people = os.getenv("DEMO_PASSWORD", ""), DEMO
        if not password:
            raise SystemExit("Set DEMO_PASSWORD in .env first.")
    else:
        password, people = getpass.getpass("Password: "), ((a.username, a.name, a.role),)
    try:
        with create_engine(settings.postgres_url).begin() as c:
            for username, name, role in people:
                save_user(c, username, name, role, password)
                print(f"saved {username} ({role})")
    except ValueError as e:
        raise SystemExit(str(e)) from None


if __name__ == "__main__":
    main()
