"""Demo data: users 24010301-24010306 and staff (password demo123, stored only as a bcrypt hash) and the demo tickets
of app.js. Everything is fictional.

    python seed.py          creates the tables and seeds an empty database
    python seed.py --reset  drops all tables first (demo data only!)

The server also runs init_db() at start-up: tables are created if missing and seeded if the users table is empty.
"""
import logging
import sys
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

import models  # noqa: F401 - registers the tables
from db import Base, SessionLocal, engine
from models import Ticket, User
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


def seed(db: Session) -> bool:
    """Seeds an empty database. Returns True if something was added."""
    if db.scalar(select(func.count()).select_from(User)):
        return False
    for login, role, name in USERS:
        db.add(User(login=login, role=role, name=name, password_hash=hash_password(DEMO_PASSWORD)))
    if not db.scalar(select(func.count()).select_from(Ticket)):
        db.add_all(_tickets(datetime.now(timezone.utc)))
    db.commit()
    if db.get_bind().dialect.name == "postgresql":
        # explicit ids do not move the sequence: the next ticket must get 10232, not 1
        db.execute(text("SELECT setval(pg_get_serial_sequence('tickets', 'id'), (SELECT MAX(id) FROM tickets))"))
        db.commit()
    log.info("demo data seeded")
    return True


def init_db() -> None:
    """Creates the tables that do not exist yet (no migrations) and seeds an empty database."""
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed(db)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    if "--reset" in sys.argv:
        Base.metadata.drop_all(bind=engine)
    init_db()
    print("ok")
