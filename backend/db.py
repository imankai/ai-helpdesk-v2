"""Database engine and session.

DATABASE_URL comes from the environment. On Render it is the Neon *pooled* connection string
(postgres://...-pooler...neon.tech/db?sslmode=require). Locally and in tests it may be SQLite.
"""
import logging
import os
import time

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

log = logging.getLogger("helpdesk.db")

DEFAULT_URL = "sqlite:///./helpdesk.db"


def normalize_url(url: str) -> str:
    """postgres:// and postgresql:// -> postgresql+psycopg:// (psycopg 3). Query parameters such as
    ?sslmode=require are kept as they are."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def make_engine(url: str | None = None) -> Engine:
    url = normalize_url(url or os.environ.get("DATABASE_URL") or DEFAULT_URL)
    if url.startswith("sqlite"):
        kwargs: dict = {"connect_args": {"check_same_thread": False}}
        if url in ("sqlite://", "sqlite:///:memory:"):
            kwargs["poolclass"] = StaticPool      # one shared in-memory database (tests)
        return create_engine(url, **kwargs)
    return create_engine(
        url,
        # Neon's pooled endpoint is PgBouncer in transaction mode: server-side prepared statements must be off
        connect_args={"prepare_threshold": None, "connect_timeout": 15},
        pool_pre_ping=True,        # a connection closed while Neon was idle is replaced, not reported as an error
        pool_recycle=300,
        pool_size=5,
        max_overflow=5,
        pool_timeout=30,
    )


engine = make_engine()
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    """FastAPI dependency: one session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def ping(attempts: int = 2) -> bool:
    """SELECT 1. A Neon database wakes up in 1-2 seconds after idling, so one retry after a short pause."""
    for i in range(attempts):
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
            return True
        except Exception as e:  # noqa: BLE001 - only the type is logged, never the connection string
            log.warning("database ping failed (%s), attempt %d", type(e).__name__, i + 1)
            if i + 1 < attempts:
                time.sleep(1.5)
    return False


def new_session() -> Session:
    return SessionLocal()
