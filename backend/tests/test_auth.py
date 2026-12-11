import time

import jwt
from sqlalchemy import select

from db import SessionLocal
from models import User
from security import JWT_SECRET
from seed import USERS
from tests.conftest import auth, token


def test_health_needs_no_database(client):
    assert client.get("/api/health").json() == {"status": "ok"}
    assert client.get("/api/health/db").json()["database"] == "ok"


def test_login_ok(client):
    r = client.post("/api/auth/login", json={"login": "240103028", "password": "demo123"})
    assert r.status_code == 200
    body = r.json()
    assert body["role"] == "student" and body["login"] == "240103028" and body["name"] == "Imangali"
    claims = jwt.decode(body["access_token"], JWT_SECRET, algorithms=["HS256"])
    assert claims["sub"] == "240103028" and claims["role"] == "student"
    assert 11.9 * 3600 < claims["exp"] - claims["iat"] <= 12 * 3600
    staff = client.post("/api/auth/login", json={"login": "STAFF", "password": "demo123"}).json()
    assert staff["role"] == "staff"


def test_login_wrong_password_or_id(client):
    for body in ({"login": "240103028", "password": "wrong"}, {"login": "999999999", "password": "demo123"}):
        r = client.post("/api/auth/login", json=body)
        assert r.status_code == 401
        assert r.json() == {"error": "invalid_credentials"}       # no detail which part was wrong


def test_login_must_be_9_digits_or_staff(client):
    """A student ID has exactly 9 digits (year of admission, programme, number); the staff login is "staff"."""
    for bad in ("12345678", "1234567890", "12345678a", "abc", "staff1", " ", "２４０１０３０２８"):
        r = client.post("/api/auth/login", json={"login": bad, "password": "demo123"})
        assert r.status_code == 422, bad
        assert r.json() == {"error": "validation_error"}
    for ok in ("240103028", " 240103028 ", "260103903", "Staff"):
        assert client.post("/api/auth/login", json={"login": ok, "password": "demo123"}).status_code == 200, ok


def test_passwords_are_stored_as_bcrypt_hashes(client):
    with SessionLocal() as db:
        users = db.scalars(select(User)).all()
    assert len(users) == len(USERS)
    assert all(u.password_hash.startswith("$2") and "demo123" not in u.password_hash for u in users)


def test_429_after_10_failed_attempts(client):
    for _ in range(10):
        assert client.post("/api/auth/login", json={"login": "250103176", "password": "nope"}).status_code == 401
    r = client.post("/api/auth/login", json={"login": "250103176", "password": "demo123"})   # even the right password
    assert r.status_code == 429
    assert int(r.headers["Retry-After"]) > 0


def test_guest_token(client):
    r = client.post("/api/auth/guest")
    assert r.status_code == 200 and r.json()["role"] == "guest" and r.json()["login"].startswith("guest-")
    # a visitor cannot see tickets
    assert client.get("/api/tickets", headers=auth(r.json()["access_token"])).status_code == 403


def test_forged_expired_and_missing_tokens_get_401(client):
    now = int(time.time())
    forged = jwt.encode({"sub": "staff", "role": "staff", "iat": now, "exp": now + 3600}, "another-secret-of-the-same-length-0123456789", algorithm="HS256")
    expired = jwt.encode({"sub": "staff", "role": "staff", "iat": now - 7200, "exp": now - 60}, JWT_SECRET, algorithm="HS256")
    bad_role = jwt.encode({"sub": "staff", "role": "admin", "iat": now, "exp": now + 3600}, JWT_SECRET, algorithm="HS256")
    none_alg = jwt.encode({"sub": "staff", "role": "staff", "exp": now + 3600}, None, algorithm="none")
    short_sub = jwt.encode({"sub": "12345678", "role": "student", "iat": now, "exp": now + 3600}, JWT_SECRET, algorithm="HS256")
    for t in (forged, expired, bad_role, none_alg, short_sub, "garbage"):
        r = client.get("/api/tickets", headers=auth(t))
        assert r.status_code == 401, t
        assert r.json() == {"error": "invalid_token"}
    assert client.get("/api/tickets").status_code == 401
    assert client.get("/api/tickets", headers=auth(token(client, "staff"))).status_code == 200


def test_forged_x_forwarded_for_does_not_reset_the_limit(client):
    """Render appends the real address at the end of X-Forwarded-For; a client-supplied first entry must not count."""
    proxy = "203.0.113.7"                                  # what Render's proxy adds: the visitor's real address
    for i in range(10):
        r = client.post("/api/auth/login", json={"login": "250103176", "password": "nope"},
                        headers={"X-Forwarded-For": f"10.0.0.{i}, {proxy}"})
        assert r.status_code == 401
    # a new forged first address every time: still the same visitor
    r = client.post("/api/auth/login", json={"login": "250103176", "password": "demo123"},
                    headers={"X-Forwarded-For": f"198.51.100.99, {proxy}"})
    assert r.status_code == 429
    # another real visitor (different last address) is not blocked
    r = client.post("/api/auth/login", json={"login": "250103176", "password": "demo123"},
                    headers={"X-Forwarded-For": "203.0.113.8"})
    assert r.status_code == 200
