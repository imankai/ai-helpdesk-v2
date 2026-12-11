"""Demo data: demo students with 9-digit IDs and staff (password demo123, stored only as a bcrypt hash), the demo tickets of app.js
and, from backend/seed_data/*.json (exported from the front end), the knowledge base, the event log and the conversation history. Everything is fictional except the team's own four student IDs.

    python seed.py          creates the tables and seeds an empty database
    python seed.py --reset  drops all tables first (demo data only!)

The server also runs init_db() at start-up: tables are created if missing, old demo IDs are renamed (migrate.py), every demo user
that is missing is added and every other empty table is seeded on its own.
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
from migrate import add_seed_columns, migrate_student_ids
from models import ChatMessage, ChatSession, Conversation, ConversationMessage, Event, KbEntry, KbVersion, Ticket, User
from sanitize import clean_html, text_of
from security import hash_password

log = logging.getLogger("helpdesk.seed")

DEMO_PASSWORD = "demo123"
# student ID: 2 digits year of admission (26 = 1st year … 23 = 4th year), 4 digits programme (0103 Information Systems,
# 0107 Computer Science), 3 digits number. The team's four accounts are real IDs (3rd year Information Systems in the
# front end whatever the first digits say); the others are fictional and always numbered 9xx. Programme codes: programs.js.
USERS = [
    ("250103176", "student", "Kamshat"),
    ("240103028", "student", "Imangali"),
    ("240103004", "student", "Kenan"),
    ("240103009", "student", "Zhanibek"),
    ("250107901", "student", "Dana"),
    ("230107902", "student", "Timur"),
    ("260103903", "student", "Aruzhan"),
    ("230204904", "student", "Aigerim"),
    ("250301905", "student", "Nursultan"),
    ("240402906", "student", "Zarina"),
    ("260501907", "student", "Yerassyl"),
    ("240601908", "student", "Tomiris"),
    ("230107909", "student", "Alikhan"),
    ("250103910", "student", "Laura"),
    ("260204911", "student", "Bekzat"),
    ("240301912", "student", "Sofia"),
    ("250402913", "student", "Miras"),
    ("staff", "staff", "Help Desk Staff"),
]


def first_tickets(now: datetime) -> list[Ticket]:
    """The eight tickets of the first demo (the team, Dana and Timur) with their fixed numbers 10224-10231."""
    h = lambda n: now - timedelta(hours=n)                              # noqa: E731
    at = lambda n: int(h(n).timestamp() * 1000)                         # noqa: E731
    rows = [
        (10226, "240103009", "Zhanibek", "Registrar", "I need an enrollment certificate for the military office.", "Open", 2, "medium", [], None),
        (10227, "250103176", "Kamshat", "IT Support", "Wi-Fi in dormitory block B drops every few minutes.", "In progress", 26, "high",
         [{"text": "We passed this to the network team. Please tell us your room number.", "at": at(20)}], None),
        (10228, "240103004", "Kenan", "Finance", "My payment of 200 000 ₸ is not shown in the billing account.", "Open", 30, "high", [], None),
        (10229, "240103028", "Imangali", "Student Affairs", "How do I apply for a dormitory place for spring 2027?", "Resolved", 72, "low",
         [{"text": "Applications open on 01.12.2026 in Student Portal → Dormitory.", "at": at(70)}], None),
        (10230, "250107901", "Dana", "Registrar", "My name is spelled incorrectly in the transcript.", "Open", 19, "medium", [], None),
        (10231, "230107902", "Timur", "IT Support", "Cannot log in to the Student Portal after a password reset.", "Open", 1, "high", [], None),
        (10224, "250107901", "Dana", "Registrar", "I need a copy of my transcript.", "Resolved", 120, "low",
         [{"text": "The transcript was sent to your university email.", "at": at(118)}],
         {"stars": 5, "comment": "Fast and clear, thank you!", "at": at(117)}),
        (10225, "230107902", "Timur", "IT Support", "My portal account was locked.", "Resolved", 96, "medium",
         [{"text": "The account is unlocked. Please log in again.", "at": at(90)}],
         {"stars": 4, "comment": "Solved, but I waited a day.", "at": at(88)}),
    ]
    return [Ticket(id=n, student_id=uid, who=who, office=o, description=d, status=s, created_at=h(ago), updated_at=h(ago),
                   priority=p, replies=r, rating=rt, is_seed=True, seed_key=f"t{n}") for n, uid, who, o, d, s, ago, p, r, rt in rows]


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
    """Adds every demo user whose login does not exist yet (so a new demo student also reaches a database that is already seeded).
    Existing users are left as they are."""
    have = set(db.scalars(select(User.login)))
    missing = [u for u in USERS if u[0] not in have]
    for login, role, name in missing:
        db.add(User(login=login, role=role, name=name, password_hash=hash_password(DEMO_PASSWORD)))
    return len(missing)


def seed_tickets(db: Session) -> int:
    if not _empty(db, Ticket):
        return 0
    rows = first_tickets(datetime.now(timezone.utc))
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


def _keys(db: Session, model) -> set[str]:
    return set(db.scalars(select(model.seed_key).where(model.seed_key.is_not(None))))


def demo_tickets(now: datetime) -> list[Ticket]:
    """The demo tickets of seed_data/demo.json as new (unsaved) rows, times counted back from now. Used by the seed and by
    the demo reset (demo_reset.py)."""
    names = {u[0]: u[2] for u in USERS}
    at = lambda h: now - timedelta(hours=h)                                       # noqa: E731
    ms_ = lambda h: int(at(h).timestamp() * 1000)                                 # noqa: E731
    rows = []
    for t in load_seed("demo")["tickets"]:
        r, rep = t.get("rating"), t.get("replies", [])
        rows.append(Ticket(student_id=t["uid"], who=names[t["uid"]], office=t["office"], description=t["desc"], status=t["status"],
                           priority=t["prio"], replies=[{"text": x["text"], "at": ms_(x["ago"])} for x in rep],
                           rating={"stars": r["stars"], "comment": r["comment"], "at": ms_(r["ago"])} if r else None,
                           created_at=at(t["ago"]), updated_at=at(min([t["ago"]] + [x["ago"] for x in rep])),
                           is_seed=True, seed_key=t["key"]))
    return rows


def demo_chats(now: datetime) -> list[ChatSession]:
    """The demo live chats of seed_data/demo.json (with their messages) as new rows, times counted back from now."""
    names = {u[0]: u[2] for u in USERS}
    at = lambda m: now - timedelta(minutes=m)                                     # noqa: E731
    rows = []
    for c in load_seed("demo")["chats"]:
        msgs = c.get("msgs", [])
        s = ChatSession(owner=c["uid"], owner_role="student", who=names[c["uid"]], lang=c["lang"], status=c["status"],
                        staff_name=c.get("staff"), hist=c["hist"], created_at=at(c["ago"]),
                        updated_at=at(msgs[-1]["ago"] if msgs else c["ago"]), is_seed=True, seed_key=c["key"])
        s.messages = [ChatMessage(kind=m["by"], author=c["uid"] if m["by"] in ("s", "xs") else "staff", text=m.get("t"),
                                  created_at=at(m["ago"])) for m in msgs]
        rows.append(s)
    return rows


def seed_demo_tickets(db: Session) -> int:
    """More demo tickets of the fictional students of all programmes (seed_data/demo.json), the last ~14 days. Each has a
    seed_key: only the ones not in the database yet are added, so this also runs on a database that already has tickets."""
    have = _keys(db, Ticket)
    rows = [t for t in demo_tickets(datetime.now(timezone.utc)) if t.seed_key not in have]
    db.add_all(rows)
    return len(rows)


def seed_demo_chats(db: Session) -> int:
    """Demo live chats (seed_data/demo.json): students waiting for staff and closed chats with a few messages.
    Added by seed_key, like the demo tickets."""
    have = _keys(db, ChatSession)
    rows = [c for c in demo_chats(datetime.now(timezone.utc)) if c.seed_key not in have]
    db.add_all(rows)
    return len(rows)


# one seeder per table: each runs only while its own table is empty (the production database already has users and tickets);
# seed_users only adds the demo users that are missing, the demo tickets and chats only the ones whose seed_key is missing
SEEDERS = [("users", seed_users), ("tickets", seed_tickets), ("kb_entries", seed_kb), ("events", seed_events), ("conversations", seed_convs),
           ("demo tickets", seed_demo_tickets), ("demo chats", seed_demo_chats)]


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
    """Creates the tables that do not exist yet (existing tables are left as they are), renames the old demo IDs (before seeding,
    so that the renamed users are not added again) and seeds."""
    Base.metadata.create_all(bind=engine)
    add_seed_columns(engine)
    migrate_student_ids()
    seed_all()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    if "--reset" in sys.argv:
        Base.metadata.drop_all(bind=engine)
    init_db()
    print("ok")
