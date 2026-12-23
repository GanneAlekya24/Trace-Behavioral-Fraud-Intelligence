"""Sign-in and user endpoints."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..auth.security import TOKEN_LIFE, create_token
from ..auth.users import User, authenticate, list_users
from .deps import Conn, CurrentUser, at_least

router = APIRouter(prefix="/api", tags=["auth"])


class LoginIn(BaseModel):
    username: Annotated[str, Field(min_length=1, max_length=100)]
    password: Annotated[str, Field(min_length=1, max_length=200)]


class LoginOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: User


@router.post("/auth/login", response_model=LoginOut)
def login(body: LoginIn, c: Conn) -> LoginOut:
    user = authenticate(c, body.username, body.password)
    if user is None:
        raise HTTPException(401, "Wrong username or password")
    return LoginOut(access_token=create_token(user.user_id), expires_in=int(TOKEN_LIFE.total_seconds()), user=user)


@router.get("/auth/me", response_model=User)
def me(user: CurrentUser) -> User:
    return user


@router.get("/users", response_model=list[User], dependencies=[Depends(at_least("admin"))])
def users(c: Conn) -> list[User]:
    return list_users(c)
