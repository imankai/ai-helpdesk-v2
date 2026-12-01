from db import normalize_url

SITE = "https://ai-helpdesk-v2.netlify.app"


def preflight(client, origin):
    return client.options("/api/tickets", headers={"Origin": origin, "Access-Control-Request-Method": "GET",
                                                   "Access-Control-Request-Headers": "authorization"})


def test_site_origin_allowed(client):
    r = preflight(client, SITE)
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] == SITE
    r = client.get("/api/health", headers={"Origin": SITE})
    assert r.headers["access-control-allow-origin"] == SITE


def test_foreign_origin_gets_no_permission(client):
    for origin in ("https://evil.example", SITE + ".evil.com", "http://localhost:9999", "null"):
        r = preflight(client, origin)
        assert "access-control-allow-origin" not in r.headers, origin
        r = client.get("/api/health", headers={"Origin": origin})
        assert "access-control-allow-origin" not in r.headers, origin


def test_errors_have_no_details(client):
    r = client.get("/api/nope")
    assert r.status_code == 404 and r.json() == {"error": "not_found"}
    r = client.post("/api/auth/login", json={"login": 5})
    assert r.status_code == 422 and r.json() == {"error": "validation_error"}


def test_database_url_normalised():
    neon = "postgres://u:p@ep-x-pooler.eu-central-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require"
    assert normalize_url(neon) == "postgresql+psycopg://u:p@ep-x-pooler.eu-central-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require"
    assert normalize_url("postgresql://u@h/db?sslmode=require") == "postgresql+psycopg://u@h/db?sslmode=require"
    assert normalize_url("sqlite://") == "sqlite://"


def test_docs_enabled(client):
    assert client.get("/docs").status_code == 200
    paths = client.get("/openapi.json").json()["paths"]
    assert {"/api/auth/login", "/api/tickets", "/api/ask", "/api/health"} <= set(paths)


def test_tokens_redacted_in_server_log():
    import logging
    from main import RedactTokens
    rec = logging.LogRecord("uvicorn.error", logging.INFO, "", 0, '%s - "WebSocket %s" [accepted]',
                            ("127.0.0.1:5000", "/ws/chat?token=eyJhbGciOi.payload.sig"), None)
    RedactTokens().filter(rec)
    assert "eyJ" not in rec.getMessage() and "token=***" in rec.getMessage()
