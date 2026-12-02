"""Demo data: users 24010301-24010306 and staff (password demo123, stored only as a bcrypt hash), the demo tickets of app.js
and, from backend/seed_data/*.json (exported from the front end), the knowledge base, the event log and the conversation history. Everything is fictional.

    python seed.py          creates the tables and seeds an empty database
    python seed.py --reset  drops all tables first (demo data only!)

The server also runs init_db() at start-up: tables are created if missing and every empty table is seeded on its own.
"""
import json
import logging
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

import models  # noqa: F401 - registers the tables
from db import Base, SessionLocal, engine
from models import Conversation, ConversationMessage, Event, KbEntry, KbVersion, Ticket, User
from sanitize import clean_html, text_of
from security import hash_password

log = logging.getLogger("helpdesk.seed")

DEMO_PASSWORD = "demo123"
USERS = [
    ("24010301", "student", "Kamshat"),
    ("24010302", "student", "Imangali"),
    ("24010303", "student", "Kenan"),
    ("24010304", "student", "Zhanibek"),
    ("24010305", "student", "Dana"),
    ("24010306", "student", "Timur"),
    ("staff", "staff", "Help Desk Staff"),
]


def _tickets(now: datetime) -> list[Ticket]:
    h = lambda n: now - timedelta(hours=n)                              # noqa: E731
    at = lambda n: int(h(n).timestamp() * 1000)                         # noqa: E731
    rows = [
        (10226, "24010304", "Zhanibek", "Registrar", "I need an enrollment certificate for the military office.", "Open", 2, "medium", [], None),
        (10227, "24010301", "Kamshat", "IT Support", "Wi-Fi in dormitory block B drops every few minutes.", "In progress", 26, "high",
         [{"text": "We passed this to the network team. Please tell us your room number.", "at": at(20)}], None),
        (10228, "24010303", "Kenan", "Finance", "My payment of 200 000 ₸ is not shown in the billing account.", "Open", 30, "high", [], None),
        (10229, "24010302", "Imangali", "Student Affairs", "How do I apply for a dormitory place for spring 2027?", "Resolved", 72, "low",
         [{"text": "Applications open on 01.12.2026 in Student Portal → Dormitory.", "at": at(70)}], None),
        (10230, "24010305", "Dana", "Registrar", "My name is spelled incorrectly in the transcript.", "Open", 19, "medium", [], None),
        (10231, "24010306", "Timur", "IT Support", "Cannot log in to the Student Portal after a password reset.", "Open", 1, "high", [], None),
        (10224, "24010305", "Dana", "Registrar", "I need a copy of my transcript.", "Resolved", 120, "low",
         [{"text": "The transcript was sent to your university email.", "at": at(118)}],
         {"stars": 5, "comment": "Fast and clear, thank you!", "at": at(117)}),
        (10225, "24010306", "Timur", "IT Support", "My portal account was locked.", "Resolved", 96, "medium",
         [{"text": "The account is unlocked. Please log in again.", "at": at(90)}],
         {"stars": 4, "comment": "Solved, but I waited a day.", "at": at(88)}),
    ]
    return [Ticket(id=n, student_id=uid, who=who, office=o, description=d, status=s, created_at=h(ago), updated_at=h(ago),
                   priority=p, replies=r, rating=rt) for n, uid, who, o, d, s, ago, p, r, rt in rows]


SEED_DIR = Path(__file__).with_name("seed_data")


def load_seed(name: str):
    """backend/seed_data/<name>.json, exported from the front end by tools/export_seed.html."""
    return json.loads((SEED_DIR / f"{name}.json").read_text(encoding="utf-8"))


def _empty(db: Session, model) -> bool:
    return not db.scalar(select(func.count()).select_from(model))


def _at(now: datetime, offset_ms) -> datetime:
    """Seed times are offsets from the moment of export; they are counted from the moment of seeding."""
    return now + timedelta(milliseconds=offset_ms or 0)


def seed_users(db: Session) -> int:
    if not _empty(db, User):
        return 0
    for login, role, name in USERS:
        db.add(User(login=login, role=role, name=name, password_hash=hash_password(DEMO_PASSWORD)))
    return len(USERS)


def seed_tickets(db: Session) -> int:
    if not _empty(db, Ticket):
        return 0
    rows = _tickets(datetime.now(timezone.utc))
    db.add_all(rows)
    db.flush()
    if db.get_bind().dialect.name == "postgresql":
        # explicit ids do not move the sequence: the next ticket must get 10232, not 1
        db.execute(text("SELECT setval(pg_get_serial_sequence('tickets', 'id'), (SELECT MAX(id) FROM tickets))"))
    return len(rows)


def seed_kb(db: Session) -> int:
    if not _empty(db, KbEntry):
        return 0
    now = datetime.now(timezone.utc)
    entries = load_seed("kb")
    for pos, e in enumerate(entries):
        entry = KbEntry(id=e["id"], kind=e["kind"], intent=e.get("intent"), status=e.get("status", "published"),
                        vn=e["vn"], position=pos, created_at=_at(now, e["vers"][0]["at"]), updated_at=_at(now, e["vers"][-1]["at"]))
        entry.versions = [KbVersion(n=v["n"], act=v["act"], author=v["by"], created_at=_at(now, v["at"]), cat=v["cat"], src=v["src"],
                                    q=v["q"], a=v["a"], x=v.get("x")) for v in e["vers"]]
        db.add(entry)
    return len(entries)


def seed_events(db: Session) -> int:
    """Demo question log and ratings for Analytics and the Review queue (front end: seedEvents)."""
    if not _empty(db, Event):
        return 0
    now = datetime.now(timezone.utc)
    rows = load_seed("events")
    for e in rows:
        at = _at(now, e["at"])
        db.add(Event(kind=e["k"], intent=e.get("i"), text=e.get("t"), up=e.get("v"), question=e.get("q"), answer=e.get("a"),
                     comment=e.get("c"), ai_result=e.get("r"), role=e.get("role") or ("student" if e.get("uid") else "guest"),
                     owner=e.get("uid"), reviewed_at=_at(now, e["rev"]) if e.get("rev") else None, created_at=at, updated_at=at))
    return len(rows)


def seed_convs(db: Session) -> int:
    """Demo conversation history of the demo students (front end: seedConvs)."""
    if not _empty(db, Conversation):
        return 0
    now, n = datetime.now(timezone.utc), 0
    for u in load_seed("convs"):
        for c in u["convs"]:
            conv = Conversation(cid=c["id"], owner=u["uid"], created_at=_at(now, c["at"]), updated_at=_at(now, c["upd"]))
            for m in c["msgs"]:
                html = clean_html(m["h"])
                conv.messages.append(ConversationMessage(cls=m["c"], html=html, text=m.get("t") or text_of(html), created_at=_at(now, m["at"])))
            db.add(conv)
            n += 1
    return n


# one seeder per table: each runs only while its own table is empty (the production database already has users and tickets)
SEEDERS = [("users", seed_users), ("tickets", seed_tickets), ("kb_entries", seed_kb), ("events", seed_events), ("conversations", seed_convs)]


def seed_all() -> dict[str, int]:
    """Runs every seeder in its own transaction. Safe to run twice and from two processes at once: a seeder whose table is
    not empty adds nothing, and if another process seeded the same table a moment earlier, the duplicate insert is rolled back."""
    added = {}
    for name, fn in SEEDERS:
        with SessionLocal() as db:
            try:
                n = fn(db)
                db.commit()
            except IntegrityError:
                db.rollback()
                n = 0
                log.info("%s: seeded by another process, skipped", name)
            if n:
                log.info("%s: %d demo rows seeded", name, n)
                added[name] = n
    return added


def init_db() -> None:
    """Creates the tables that do not exist yet (no migrations; existing tables are left as they are) and seeds every empty table."""
    Base.metadata.create_all(bind=engine)
    seed_all()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    if "--reset" in sys.argv:
        Base.metadata.drop_all(bind=engine)
    init_db()
    print("ok")
