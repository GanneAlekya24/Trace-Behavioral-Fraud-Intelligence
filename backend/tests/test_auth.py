from datetime import datetime, timedelta, timezone

import jwt
import pytest
from sqlalchemy import text

from app.auth.security import create_token, hash_password, read_token, verify_password
from app.auth.users import save_user
from test_api import PASSWORD, client, engine, pytestmark as needs_db, sign_in  # noqa: F401


def test_passwords_are_salted_and_checked():
    a, b = hash_password("correct horse"), hash_password("correct horse")
    assert a != b and "correct" not in a
    assert verify_password("correct horse", a) and not verify_password("wrong horse", a)


def test_tokens_expire_and_cannot_be_forged():
    assert read_token(create_token(7)) == 7
    assert read_token(create_token(7, datetime.now(timezone.utc) - timedelta(hours=9))) is None
    forged = {"sub": "7", "exp": datetime.now(timezone.utc) + timedelta(hours=1)}
    assert read_token(jwt.encode(forged, "x" * 40, algorithm="HS256")) is None
    assert read_token(jwt.encode(forged, None, algorithm="none")) is None
    assert read_token("rubbish") is None


@needs_db
def test_sign_in(client):
    ok = client.post("/api/auth/login", json=dict(username=" Analyst ", password=PASSWORD))
    assert ok.status_code == 200 and ok.json()["user"]["role"] == "analyst" and "password" not in ok.text
    wrong = [client.post("/api/auth/login", json=dict(username=u, password=p)) for u, p in (("analyst", "nope"), ("ghost", PASSWORD))]
    assert [r.status_code for r in wrong] == [401, 401] and wrong[0].json() == wrong[1].json()  # does not reveal who exists


@needs_db
@pytest.mark.parametrize("path", ["/api/summary", "/api/alerts", "/api/transactions/T0", "/api/customers/C1", "/api/customers/C1/transactions",
                                  "/api/entities/device/D1", "/api/rules", "/api/evaluation", "/api/model", "/api/users", "/api/auth/me"])
def test_everything_needs_sign_in(client, path):
    client.headers.pop("Authorization")
    assert client.get(path).status_code == 401


@needs_db
def test_roles_and_deactivation_apply_immediately(client, engine):
    assert client.get("/api/users").status_code == 403
    assert len(sign_in(client, "admin").get("/api/users").json()) == 3
    with engine.begin() as c:
        c.execute(text("update users set active = false where username = 'admin'"))
    assert client.get("/api/auth/me").status_code == 401
    with engine.begin() as c:
        save_user(c, "admin", "Admin", "admin", PASSWORD)
    assert client.get("/api/auth/me").status_code == 200


@needs_db
def test_short_passwords_are_refused(engine):
    with engine.begin() as c, pytest.raises(ValueError):
        save_user(c, "x", "X", "analyst", "short")
