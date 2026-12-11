"""HelpDesk v2 API: FastAPI + PostgreSQL (Neon) + Gemini.

    uvicorn main:app --reload            local run (see README)
    /docs                                Swagger UI
"""
import logging
import re
import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

import db
from routers import admin, ai, auth, chat, convs, events, kb, tickets
from security import allowed_origins

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)       # request lines are not needed in the log
log = logging.getLogger("helpdesk")


class RedactTokens(logging.Filter):
    """uvicorn logs the WebSocket URL (/ws/chat?token=...): the JWT must not end up in the server log."""
    RE = re.compile(r"(token=)[^\s&\"']+")

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        if "token=" in msg:
            record.msg, record.args = self.RE.sub(r"\g<1>***", msg), None
        return True


for _name in ("uvicorn.access", "uvicorn.error"):
    logging.getLogger(_name).addFilter(RedactTokens())

_db_ready = threading.Event()
_db_lock = threading.Lock()


def ensure_db(attempts: int = 3) -> bool:
    """create_all + seed, once. A sleeping Neon database needs a moment, so a few attempts with a pause."""
    if _db_ready.is_set():
        return True
    with _db_lock:
        if _db_ready.is_set():
            return True
        from seed import init_db
        for i in range(attempts):
            try:
                init_db()
                _db_ready.set()
                return True
            except Exception as e:  # noqa: BLE001 - only the type: the message may contain the host name
                log.error("database init failed (%s), attempt %d of %d", type(e).__name__, i + 1, attempts)
                if i + 1 < attempts:
                    time.sleep(2)
    return False


@asynccontextmanager
async def lifespan(app: FastAPI):
    # in a thread: the server answers /api/health at once even while the database wakes up
    threading.Thread(target=ensure_db, daemon=True).start()
    yield


app = FastAPI(
    title="HelpDesk v2 API",
    version="2.0.0",
    description="University Help Desk (student project). Sign in with POST /api/auth/login "
                "(demo: 240103028 / demo123, staff / demo123), copy access_token and press **Authorize**.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins(),
    allow_credentials=False,                  # the token travels in the Authorization header, not in cookies
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
    max_age=600,
)


@app.middleware("http")
async def db_ready_guard(request: Request, call_next):
    """Requests that need the database wait for the start-up init (or retry it) and get 503 if the database is down."""
    path = request.url.path
    if (path.startswith("/api/") and not path.startswith("/api/health") and path != "/api/ask"
            and request.method != "OPTIONS" and not _db_ready.is_set()):
        from fastapi.concurrency import run_in_threadpool
        if not await run_in_threadpool(ensure_db, 1):
            return JSONResponse({"error": "db_unavailable"}, status_code=503)
    return await call_next(request)


# ---------- errors without details ----------
@app.exception_handler(StarletteHTTPException)
async def http_error(request: Request, exc: StarletteHTTPException):
    detail = exc.detail if isinstance(exc.detail, str) and exc.detail.isidentifier() else {
        404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "error")
    return JSONResponse({"error": detail}, status_code=exc.status_code, headers=getattr(exc, "headers", None))


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    return JSONResponse({"error": "validation_error"}, status_code=422)


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    log.exception("unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse({"error": "internal_error"}, status_code=500)


# ---------- health ----------
@app.get("/api/health", tags=["health"], summary="The server is up (no database call)")
def health():
    return {"status": "ok"}


@app.get("/api/health/db", tags=["health"], summary="The database answers")
def health_db():
    if db.ping() and ensure_db(1):
        return {"status": "ok", "database": "ok"}
    return JSONResponse({"status": "error", "database": "unavailable"}, status_code=503)


app.include_router(auth.router)
app.include_router(tickets.router)
app.include_router(chat.router)
app.include_router(kb.router)
app.include_router(events.router)
app.include_router(convs.router)
app.include_router(ai.router)
app.include_router(admin.router)
