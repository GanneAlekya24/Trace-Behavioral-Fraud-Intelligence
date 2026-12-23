"""Shared request dependencies: database connection, signed-in user, role checks."""
from functools import lru_cache
from typing import Annotated, Callable

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import Connection, Engine

from ..auth.security import read_token
from ..auth.users import RANK, Role, User, get_user
from ..detection.store import db
from .privacy import set_role


@lru_cache
def get_engine() -> Engine:
    return db()


def get_conn(engine: Annotated[Engine, Depends(get_engine)]):
    with engine.connect() as c:
        yield c


Conn = Annotated[Connection, Depends(get_conn)]
_bearer = HTTPBearer(auto_error=False)


def current_user(c: Conn, cred: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]) -> User:
    user_id = read_token(cred.credentials) if cred else None
    user = get_user(c, user_id) if user_id is not None else None
    if user is None:
        raise HTTPException(401, "Please sign in", headers={"WWW-Authenticate": "Bearer"})
    return user


CurrentUser = Annotated[User, Depends(current_user)]


async def viewer(user: CurrentUser) -> User:
    """Signed-in user, remembered for this request so responses can mask personal data by role (see privacy.py).
    async on purpose: a value set here is visible to the endpoint; one set in a worker thread would be lost."""
    set_role(user.role)
    return user


def at_least(role: Role) -> Callable[[User], User]:
    """Roles are a ladder: analyst < senior investigator < admin."""
    def check(user: CurrentUser) -> User:
        if RANK[user.role] < RANK[role]:
            raise HTTPException(403, "Your role does not allow this")
        return user
    return check
