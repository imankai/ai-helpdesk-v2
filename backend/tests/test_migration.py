"""The start-up migration of the old 8-digit demo IDs to 9-digit student IDs (migrate.py)."""
import time
from datetime import datetime, timezone

import jwt
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from sqlalchemy import func, select

import main
from db import Base, SessionLocal, engine
from migrate import ID_MAP, migrate_student_ids
from models import ChatMessage, ChatSession, Conversation, ConversationMessage, Event, Ticket, User
from security import JWT_SECRET, create_token, hash_password, login_limiter
from seed import USERS, init_db
from tests.conftest import auth

OLD_IMANGALI, NEW_IMANGALI = "24010302", "240103028"
OLD_KAMSHAT, NEW_KAMSHAT = "24010301", "250103176"
LONG_AGO = datetime(2026, 11, 1, 12, 0, tzinfo=timezone.utc)


def _old_database():
    """A database as the first demo left it: the six old users and staff, a ticket, a live chat, conversations and a rating."""
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    names = {"24010301": "Kamshat", "24010302": "Imangali", "24010303": "Kenan", "24010304": "Zhanibek",
             "24010305": "Dana", "24010306": "Timur"}
    pw = hash_password("demo123")
    with SessionLocal() as db:
        db.add_all([User(login=k, role="student", name=v, password_hash=pw) for k, v in names.items()])
        db.add(User(login="staff", role="staff", name="Help Desk Staff", password_hash=pw))
        db.add(Ticket(id=10229, student_id=OLD_IMANGALI, who="Imangali", office="Student Affairs", description="Dormitory?",
                      status="Resolved", replies=[], created_at=LONG_AGO, updated_at=LONG_AGO))
        db.add(Ticket(id=10227, student_id=OLD_KAMSHAT, who="Kamshat", office="IT Support", description="Wi-Fi",
                      replies=[], created_at=LONG_AGO, updated_at=LONG_AGO))
        s = ChatSession(owner=OLD_IMANGALI, owner_role="student", who="Imangali", status="active", staff_name="Help Desk Staff",
                        hist=[], created_at=LONG_AGO, updated_at=LONG_AGO)
        s.messages = [ChatMessage(kind="s", author=OLD_IMANGALI, text="Hello"), ChatMessage(kind="t", author="staff", text="Hi")]
        db.add(s)
        for cid in (f"d-{OLD_IMANGALI}-add", "d-2-wifi", "c-own"):
            c = Conversation(cid=cid, owner=OLD_IMANGALI, created_at=LONG_AGO, updated_at=LONG_AGO)
            c.messages = [ConversationMessage(cls="row me", html="<div class=\"bub\">q</div>", text="q")]
            db.add(c)
        db.add(Event(kind="fb", up=True, question="q", answer="a", role="student", owner=OLD_KAMSHAT,
                     created_at=LONG_AGO, updated_at=LONG_AGO))
        db.commit()


def _count(db, model, *where) -> int:
    return db.scalar(select(func.count()).select_from(model).where(*where))


@pytest.fixture()
def migrated():
    _old_database()
    init_db()                                        # what the server runs at start-up: migrate, then seed
    main._db_ready.set()
    login_limiter.reset()
    yield TestClient(main.app)


def test_old_ids_are_renamed_and_their_data_moves(migrated):
    with SessionLocal() as db:
        logins = set(db.scalars(select(User.login)))
        assert logins == {u[0] for u in USERS}                      # every new ID, the new first-year student, staff
        assert not logins & set(ID_MAP)                              # no old ID left
        assert db.scalar(select(User.name).where(User.login == NEW_IMANGALI)) == "Imangali"
        assert db.get(Ticket, 10229).student_id == NEW_IMANGALI and db.get(Ticket, 10227).student_id == NEW_KAMSHAT
        assert db.get(Ticket, 10229).who == "Imangali"
        s = db.scalar(select(ChatSession))
        assert s.owner == NEW_IMANGALI and [m.author for m in s.messages] == [NEW_IMANGALI, "staff"]
        cids = set(db.scalars(select(Conversation.cid).where(Conversation.owner == NEW_IMANGALI)))
        assert cids == {f"d-{NEW_IMANGALI}-add", "d-2-wifi", "c-own"}
        assert db.scalar(select(Event.owner)) == NEW_KAMSHAT
        for model, col in ((Ticket, Ticket.student_id), (ChatSession, ChatSession.owner), (ChatMessage, ChatMessage.author),
                           (Conversation, Conversation.owner), (Event, Event.owner)):
            assert _count(db, model, col.in_(list(ID_MAP))) == 0
        # the rename is not a new activity: updated_at stays
        assert db.get(Ticket, 10229).updated_at.replace(tzinfo=timezone.utc) == LONG_AGO
        # the first demo's tickets were not seeded again on top of the existing ones (only the new demo tickets were added)
        assert _count(db, Ticket, Ticket.is_seed.is_(False)) == 2
        assert _count(db, Ticket, Ticket.seed_key.like("t%")) == 0


def test_running_twice_changes_nothing_and_adds_no_duplicates(migrated):
    def snapshot():
        with SessionLocal() as db:
            return (sorted(db.scalars(select(User.login))), sorted((t.id, t.student_id) for t in db.scalars(select(Ticket))),
                    sorted((c.owner, c.cid) for c in db.scalars(select(Conversation))), _count(db, ChatMessage), _count(db, Event))
    before = snapshot()
    assert migrate_student_ids() == 0
    init_db()
    init_db()
    assert snapshot() == before
    with SessionLocal() as db:
        assert _count(db, User) == len(USERS)
        assert _count(db, User, User.login == NEW_IMANGALI) == 1


def test_new_id_already_there_is_not_duplicated(migrated):
    """An old account whose new ID already exists is neither renamed into a duplicate nor deleted; its tickets still move."""
    with SessionLocal() as db:
        db.add(User(login=OLD_IMANGALI, role="student", name="Imangali", password_hash=hash_password("demo123")))
        db.add(Ticket(id=10300, student_id=OLD_IMANGALI, who="Imangali", office="Finance", description="late", replies=[]))
        db.commit()
    migrate_student_ids()
    with SessionLocal() as db:
        assert _count(db, User, User.login == NEW_IMANGALI) == 1
        assert _count(db, User, User.login == OLD_IMANGALI) == 1     # kept, not deleted
        assert db.get(Ticket, 10300).student_id == NEW_IMANGALI


def test_sign_in_with_new_ids_only(migrated):
    c = migrated
    r = c.post("/api/auth/login", json={"login": NEW_IMANGALI, "password": "demo123"})
    assert r.status_code == 200 and r.json()["login"] == NEW_IMANGALI and r.json()["name"] == "Imangali"
    mine = c.get("/api/tickets", headers=auth(r.json()["access_token"])).json()
    assert {t["n"] for t in mine} == {10229}
    assert c.post("/api/auth/login", json={"login": "260103903", "password": "demo123"}).status_code == 200
    for old in ID_MAP:
        assert c.post("/api/auth/login", json={"login": old, "password": "demo123"}).status_code in (401, 422)


def test_tokens_of_old_ids_get_401(migrated):
    now = int(time.time())
    old = jwt.encode({"sub": OLD_IMANGALI, "role": "student", "name": "Imangali", "iat": now, "exp": now + 3600},
                     JWT_SECRET, algorithm="HS256")
    r = migrated.get("/api/tickets", headers=auth(old))
    assert r.status_code == 401 and r.json() == {"error": "invalid_token"}
    with pytest.raises(WebSocketDisconnect) as e:
        with migrated.websocket_connect("/ws/chat?token=" + old):
            pass
    assert e.value.code == 4401
    assert migrated.get("/api/tickets", headers=auth(create_token(NEW_IMANGALI, "student", "Imangali"))).status_code == 200


def test_fresh_database_gets_the_new_ids(client):
    with SessionLocal() as db:
        assert set(db.scalars(select(User.login))) == {u[0] for u in USERS}
        assert not set(db.scalars(select(Ticket.student_id))) & set(ID_MAP)
    assert migrate_student_ids() == 0

