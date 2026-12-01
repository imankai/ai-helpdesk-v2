"""Test set-up: an in-memory SQLite database, a fixed JWT secret, fast bcrypt and no network (Gemini is mocked)."""
import os

os.environ["DATABASE_URL"] = "sqlite://"
os.environ["JWT_SECRET"] = "test-secret-not-for-production-0123456789"
os.environ["BCRYPT_ROUNDS"] = "4"
os.environ["ALLOWED_ORIGINS"] = "https://ai-helpdesk-v2.netlify.app,http://localhost:8000"
for k in ("GEMINI_API_KEY", "GEMINI_MODEL", "GEMINI_FALLBACK_MODEL"):
    os.environ.pop(k, None)

import httpx  # noqa: E402
import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import main  # noqa: E402
from db import Base, engine  # noqa: E402
from routers import ai  # noqa: E402
from security import login_limiter  # noqa: E402
from seed import init_db  # noqa: E402


@pytest.fixture()
def client():
    Base.metadata.drop_all(bind=engine)
    init_db()
    main._db_ready.set()
    login_limiter.reset()
    ai.TRANSPORT = httpx.MockTransport(lambda req: (_ for _ in ()).throw(AssertionError("unexpected network call")))
    yield TestClient(main.app)
    ai.TRANSPORT = None


def token(client: TestClient, login: str, password: str = "demo123") -> str:
    r = client.post("/api/auth/login", json={"login": login, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def auth(t: str) -> dict:
    return {"Authorization": "Bearer " + t}
