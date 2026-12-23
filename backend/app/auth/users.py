"""Reading and writing user accounts."""
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import Connection, text

from .security import hash_password, verify_password

Role = Literal["analyst", "senior_investigator", "admin"]
RANK: dict[str, int] = {"analyst": 1, "senior_investigator": 2, "admin": 3}
MIN_PASSWORD = 10
_NOBODY = hash_password("no such user")
_COLS = "user_id, username, name, role, active"


class User(BaseModel):
    user_id: int
    username: str
    name: str
    role: Role
    active: bool


def get_user(c: Connection, user_id: int) -> User | None:
    r = c.execute(text(f"select {_COLS} from users where user_id = :i and active"), {"i": user_id}).mappings().first()
    return User(**r) if r else None


def list_users(c: Connection) -> list[User]:
    return [User(**r) for r in c.execute(text(f"select {_COLS} from users order by username")).mappings()]


def authenticate(c: Connection, username: str, password: str) -> User | None:
    r = c.execute(text(f"select {_COLS}, password_hash from users where username = :u and active"),
                  {"u": username.strip().lower()}).mappings().first()
    # Always check a password, so response time does not reveal which usernames exist.
    ok = verify_password(password, r["password_hash"] if r else _NOBODY)
    return User(**{k: v for k, v in r.items() if k != "password_hash"}) if r and ok else None


def save_user(c: Connection, username: str, name: str, role: Role, password: str) -> None:
    """Creates the user, or updates the existing one with that username."""
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"Password must have at least {MIN_PASSWORD} characters")
    c.execute(text("""insert into users (username, name, role, password_hash) values (:u, :n, :r, :p)
        on conflict (username) do update set name = excluded.name, role = excluded.role,
            password_hash = excluded.password_hash, active = true"""),
              dict(u=username.strip().lower(), n=name, r=role, p=hash_password(password)))
