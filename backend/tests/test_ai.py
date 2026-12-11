import json
import logging

import httpx
import pytest

from routers import ai
from tests.conftest import auth

KEY = "test-key-123-SECRET"
GOOD = {"question": "Can I study abroad? Mail me at me@example.com, ID 240103028", "lang": "en",
        "records": [{"id": "grant", "title": "Grant", "text": "Keep GPA 2.33", "source": "Billing", "extra": "drop me"},
                    {"id": "deans", "title": "Dean's Office", "text": "Room H205", "source": "SSC"}],
        "name": "Student Name"}


def gemini(answer: dict | None = None, status: int = 200):
    if status == 200:
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps(answer)}]}}]})
    reason = {503: "UNAVAILABLE", 429: "RESOURCE_EXHAUSTED", 404: "NOT_FOUND"}.get(status, "ERROR")
    return httpx.Response(status, json={"error": {"code": status, "status": reason, "message": "details from Google"}})


OK = {"answer": "Ask the Dean.", "sourceIds": ["deans"], "unknown": False}


@pytest.fixture()
def gem(monkeypatch):
    """Mocked Google API: each call takes the next reply; calls are recorded."""
    monkeypatch.setenv("GEMINI_API_KEY", KEY)
    monkeypatch.setattr(ai, "RETRY_WAIT", 0.05)
    state = {"calls": [], "replies": []}

    def handler(req: httpx.Request):
        state["calls"].append(req)
        return state["replies"].pop(0)()
    ai.TRANSPORT = httpx.MockTransport(handler)
    return state


@pytest.fixture()
def guest(client):
    return auth(client.post("/api/auth/guest").json()["access_token"])


def model_of(req: httpx.Request) -> str:
    return req.url.path.split("/models/")[1].split(":")[0]


def test_needs_a_token(client, gem):
    assert client.post("/api/ask", json=GOOD).status_code == 401


def test_answer_and_what_is_sent(client, gem, guest):
    gem["replies"] = [lambda: gemini(OK)]
    r = client.post("/api/ask", json=GOOD, headers=guest)
    assert r.status_code == 200 and r.json() == OK
    req = gem["calls"][0]
    assert req.headers["x-goog-api-key"] == KEY and KEY not in str(req.url)
    assert model_of(req) == "gemini-3.5-flash-lite"
    sent = json.loads(json.loads(req.content)["contents"][0]["parts"][0]["text"])
    assert sent["records"][0] == {"id": "grant", "title": "Grant", "text": "Keep GPA 2.33", "source": "Billing"}
    raw = req.content.decode()
    assert "Student Name" not in raw and "me@example.com" not in raw and "240103028" not in raw   # no personal data


@pytest.mark.parametrize("body", [
    {"question": "q", "lang": "de", "records": [{"id": "a", "title": "t", "text": "x"}]},
    {"question": "q", "lang": "en", "records": []},
    {"question": "  ", "lang": "en", "records": [{"id": "a", "title": "t", "text": "x"}]},
    {"question": "q", "lang": "en", "records": [{"id": "../x", "title": "t", "text": "x"}]},
    {"question": "q", "lang": "en", "records": [{"id": f"e{i}", "title": "t", "text": "x"} for i in range(81)]},
    [1, 2],
])
def test_validation_400(client, gem, guest, body):
    r = client.post("/api/ask", json=body, headers=guest)
    assert r.status_code == 400 and r.json() == {"error": "bad_request"} and not gem["calls"]


def test_bad_json_wrong_type_and_too_large(client, gem, guest):
    assert client.post("/api/ask", content="{bad", headers={**guest, "Content-Type": "application/json"}).status_code == 400
    assert client.post("/api/ask", content="x", headers={**guest, "Content-Type": "text/plain"}).status_code == 400
    big = {"question": "q", "lang": "ru", "records": [{"id": f"e{i}", "title": "t", "text": "я" * 600} for i in range(30)]}
    assert client.post("/api/ask", json=big, headers=guest).status_code == 413
    assert not gem["calls"]


def test_no_key_503(client, gem, guest, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY")
    r = client.post("/api/ask", json=GOOD, headers=guest)
    assert r.status_code == 503 and r.json() == {"error": "ai_unavailable"} and not gem["calls"]


def test_reply_citing_unknown_source_is_unknown(client, gem, guest):
    for bad in ({"answer": "Yes.", "sourceIds": ["grant", "made-up"], "unknown": False},
                {"answer": "  ", "sourceIds": ["grant"], "unknown": False},
                {"answer": "Yes.", "sourceIds": [], "unknown": False}):
        gem["replies"] = [lambda b=bad: gemini(b)]
        assert client.post("/api/ask", json=GOOD, headers=guest).json() == {"answer": "", "sourceIds": [], "unknown": True}


def test_503_retry_then_fallback_model(client, gem, guest, monkeypatch):
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", "spare-model")
    gem["replies"] = [lambda: gemini(status=503), lambda: gemini(status=503), lambda: gemini(OK)]
    r = client.post("/api/ask", json=GOOD, headers=guest)
    assert r.status_code == 200 and r.json() == OK
    assert [model_of(c) for c in gem["calls"]] == ["gemini-3.5-flash-lite", "gemini-3.5-flash-lite", "spare-model"]


def test_404_goes_to_fallback_at_once(client, gem, guest, monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL", "retired-model")
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", "spare-model")
    gem["replies"] = [lambda: gemini(status=404), lambda: gemini(OK)]
    assert client.post("/api/ask", json=GOOD, headers=guest).json() == OK
    assert [model_of(c) for c in gem["calls"]] == ["retired-model", "spare-model"]


def test_failure_without_fallback_503(client, gem, guest):
    gem["replies"] = [lambda: gemini(status=429), lambda: gemini(status=429)]
    r = client.post("/api/ask", json=GOOD, headers=guest)
    assert r.status_code == 503 and len(gem["calls"]) == 2


def test_timeout_budget(client, gem, guest, monkeypatch):
    monkeypatch.setattr(ai, "BUDGET", 0.2)

    def slow():
        raise httpx.ReadTimeout("timed out")
    gem["replies"] = [slow]
    assert client.post("/api/ask", json=GOOD, headers=guest).status_code == 503


def test_key_never_in_logs(client, gem, guest, monkeypatch, caplog):
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", "spare-model")
    caplog.set_level(logging.DEBUG)

    def boom():
        raise httpx.ConnectError("connection refused")
    gem["replies"] = [lambda: gemini(status=503), lambda: gemini(status=503), boom]
    assert client.post("/api/ask", json=GOOD, headers=guest).status_code == 503
    text = caplog.text
    assert "Gemini error 503 UNAVAILABLE model gemini-3.5-flash-lite" in text and "ConnectError" in text
    assert KEY not in text
