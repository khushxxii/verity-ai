from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text, update

from conftest import PASSWORD
from verity.auth.passwords import hash_password, verify_password
from verity.db.models import User, UserSession


def test_password_hash_round_trip():
    stored = hash_password("a long enough password")
    assert stored.startswith("$argon2id$")
    assert verify_password("a long enough password", stored)
    assert not verify_password("wrong", stored)
    assert not verify_password("anything", None)


def test_register_starts_a_session(new_client):
    client = new_client().register("Ada", "Ada@Acme.example")
    me = client.get("/auth/me").json()
    assert me["user"]["email"] == "ada@acme.example"
    assert me["organisation"] is None
    assert "password" not in str(me)


def test_session_cookie_is_protected(new_client):
    response = new_client().post(
        "/auth/register", json={"name": "Ada", "email": "a@acme.example", "password": PASSWORD}
    )
    cookie = response.headers["set-cookie"]
    assert "HttpOnly" in cookie
    assert "SameSite=lax" in cookie


def test_only_a_hash_of_the_token_is_stored(admin, tenant_db):
    token = admin.cookies["verity_session"]
    stored = tenant_db(None).scalars(select(UserSession.token_hash)).all()
    assert token not in stored
    assert all(len(value) == 64 for value in stored)


@pytest.mark.parametrize(
    "body",
    [
        {"name": "A", "email": "not-an-email", "password": PASSWORD},
        {"name": "A", "email": "a@b.example", "password": "short"},
        {"name": " ", "email": "a@b.example", "password": PASSWORD},
        {"name": "A", "email": "a@b.example", "password": PASSWORD, "role": "admin"},
    ],
)
def test_invalid_registration_is_rejected(new_client, body):
    response = new_client().post("/auth/register", json=body)
    assert response.status_code == 422
    assert body["password"] not in response.text


def test_duplicate_email_is_rejected(admin, new_client):
    response = new_client().post(
        "/auth/register", json={"name": "X", "email": "ADA@acme.example", "password": PASSWORD}
    )
    assert response.status_code == 409


def test_login_and_logout(admin, new_client):
    client = new_client()
    response = client.post("/auth/login", json={"email": "ada@acme.example", "password": PASSWORD})
    assert response.status_code == 200
    assert client.get("/auth/me").json()["organisation"]["name"] == "Acme"

    token = client.cookies["verity_session"]
    assert client.post("/auth/logout").status_code == 204
    client.cookies.set("verity_session", token)
    assert client.get("/auth/me").status_code == 401


def test_wrong_password_and_unknown_email_look_the_same(admin, new_client):
    wrong = new_client().post(
        "/auth/login", json={"email": "ada@acme.example", "password": "wrong password"}
    )
    unknown = new_client().post(
        "/auth/login", json={"email": "nobody@acme.example", "password": "wrong password"}
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


def test_login_attempts_are_limited(admin, new_client):
    client = new_client()
    body = {"email": "ada@acme.example", "password": "wrong password"}
    statuses = [client.post("/auth/login", json=body).status_code for _ in range(12)]
    assert statuses[0] == 401
    assert statuses[-1] == 429
    # The right password does not get past the limit either.
    limited = client.post("/auth/login", json={**body, "password": PASSWORD})
    assert limited.status_code == 429
    assert int(limited.headers["retry-after"]) > 0


def test_expired_session_is_rejected(admin, tenant_db):
    db = tenant_db(None)
    db.execute(update(UserSession).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    db.commit()
    assert admin.get("/auth/me").status_code == 401


def test_changing_the_password_ends_other_sessions(admin, new_client):
    other = new_client()
    other.post("/auth/login", json={"email": "ada@acme.example", "password": PASSWORD})
    wrong = admin.post(
        "/auth/password", json={"current_password": "nope", "new_password": "another long one"}
    )
    assert wrong.status_code == 422
    changed = admin.post(
        "/auth/password", json={"current_password": PASSWORD, "new_password": "another long one"}
    )
    assert changed.status_code == 204
    assert admin.get("/auth/me").status_code == 200
    assert other.get("/auth/me").status_code == 401


def test_cross_site_write_is_refused(admin):
    response = admin.post(
        "/organisations", json={"name": "Evil"}, headers={"Origin": "https://evil.example"}
    )
    assert response.status_code == 403
    allowed = admin.post(
        "/organisations", json={"name": "Fine"}, headers={"Origin": "http://localhost:3000"}
    )
    assert allowed.status_code == 201


def test_sql_in_input_is_treated_as_text(admin, tenant_db):
    hostile = "'; DROP TABLE users; --"
    assert admin.patch("/organisation", json={"name": hostile}).json()["name"] == hostile
    assert admin.get("/documents", params={"q": hostile}).json()["total"] == 0
    assert tenant_db(None).scalar(select(User.name)) == "Ada"
    assert tenant_db(None).scalar(text("SELECT count(*) FROM users")) == 1


def test_oversized_request_is_refused_before_parsing(admin):
    response = admin.post("/auth/login", content=b"x" * (4 * 1024 * 1024))
    assert response.status_code == 413


def test_responses_carry_security_headers(new_client):
    headers = new_client().get("/auth/me").headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["cache-control"] == "no-store"
    assert headers["x-request-id"]
