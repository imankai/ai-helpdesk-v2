"""Programmes and years from the student ID (programs.js / programs.py) and the demo students of all programmes (seed)."""
import re
from collections import Counter

import pytest
from sqlalchemy import func, select, text

import seed
from db import SessionLocal, engine
from migrate import add_seed_columns
from models import ChatSession, Ticket, User
from programs import directory, profile, programs
from tests.conftest import auth, token

TEAM = ("240103028", "240103004", "250103176", "240103009")
NEW = {"230204904": ("0204", 4), "250301905": ("0301", 2), "240402906": ("0402", 3), "260501907": ("0501", 1),
       "240601908": ("0601", 3), "230107909": ("0107", 4), "250103910": ("0103", 2), "260204911": ("0204", 1),
       "240301912": ("0301", 3), "250402913": ("0402", 2)}


# ---------- the directory and the ID rule ----------
def test_directory_has_the_seven_programmes_in_three_languages():
    p = programs()
    assert set(p) == {"0103", "0107", "0204", "0301", "0402", "0501", "0601"}
    assert all(p[c][lang] for c in p for lang in ("en", "kk", "ru"))
    assert p["0402"]["en"] == "Law" and p["0601"]["en"] == "Foreign Language Education"
    assert {c for c in p if p[c]["demo"]} == {"0204", "0301", "0402", "0501", "0601"}     # not official SDU codes
    assert directory()["years"] == {"26": 1, "25": 2, "24": 3, "23": 4}


@pytest.mark.parametrize("login,expected", list(NEW.items()) + [
    ("250107901", ("0107", 2)), ("230107902", ("0107", 4)), ("260103903", ("0103", 1))])
def test_programme_and_year_come_from_the_id(login, expected):
    assert profile(login) == expected


def test_team_is_always_3rd_year_information_systems():
    assert all(profile(k) == ("0103", 3) for k in TEAM)
    assert profile("250103176") == ("0103", 3)                     # starts with 25, still 3rd year


@pytest.mark.parametrize("login,expected", [
    ("staff", (None, None)), ("guest-1a2b3c4d", (None, None)), ("", (None, None)), (None, (None, None)), ("12345678", (None, None)),
    ("220103999", ("0103", None)),          # admitted before 2023: no year of study in the demo
    ("249999999", (None, 3)),               # unknown programme code
])
def test_staff_visitors_and_unknown_codes(login, expected):
    assert profile(login) == expected


# ---------- seed ----------
def _counts():
    with SessionLocal() as db:
        return (db.scalar(select(func.count()).select_from(User)), db.scalar(select(func.count()).select_from(Ticket)),
                db.scalar(select(func.count()).select_from(ChatSession)))


def test_new_students_are_seeded_with_bcrypt_passwords(client):
    with SessionLocal() as db:
        users = {u.login: u for u in db.scalars(select(User))}
    assert set(NEW) | {"250107901", "230107902", "260103903"} | set(TEAM) | {"staff"} == set(users)
    assert all(users[k].password_hash.startswith("$2") and "demo123" not in users[k].password_hash for k in NEW)
    assert users["240402906"].name == "Zarina" and " " not in users["240402906"].name          # first names only
    assert client.post("/api/auth/login", json={"login": "240301912", "password": "demo123"}).status_code == 200


def test_seeding_again_adds_nothing_and_keeps_existing_data(client):
    staff = auth(token(client, "staff"))
    client.patch("/api/tickets/10229", headers=staff, json={"reply": "A manual reply", "status": "Closed"})
    t = token(client, "240103028")
    mine = client.post("/api/tickets", headers=auth(t), json={"office": "Finance", "desc": "Made by hand"}).json()
    before = _counts()
    for _ in range(3):
        assert seed.seed_all() == {}
        seed.init_db()
    assert _counts() == before
    with SessionLocal() as db:
        keys = list(db.scalars(select(Ticket.seed_key).where(Ticket.seed_key.is_not(None))))
        assert len(keys) == len(set(keys))
        t10229 = db.get(Ticket, 10229)
        assert t10229.status == "Closed" and t10229.replies[-1]["text"] == "A manual reply"     # untouched by the seed
        handmade = db.get(Ticket, mine["n"])
        assert handmade.is_seed is False and handmade.seed_key is None


def test_missing_demo_records_are_added_one_by_one(client):
    """A database that already has tickets (production) still gets the demo records it lacks, and only those."""
    with SessionLocal() as db:
        db.delete(db.scalar(select(Ticket).where(Ticket.seed_key == "demo-t-906-1")))
        db.delete(db.scalar(select(ChatSession).where(ChatSession.seed_key == "demo-c-912")))
        db.commit()
    assert seed.seed_all() == {"demo tickets": 1, "demo chats": 1}
    assert seed.seed_all() == {}


def test_demo_data_is_varied_and_fictional(client):
    demo = seed.load_seed("demo")
    per = Counter(t["uid"] for t in demo["tickets"])
    assert set(per) == set(NEW) and all(1 <= n <= 3 for n in per.values())
    assert {t["status"] for t in demo["tickets"]} == {"Open", "In progress", "Resolved", "Closed"}
    assert {t["office"] for t in demo["tickets"]} == {"Registrar", "IT Support", "Finance", "Student Affairs"}
    assert all(t["ago"] <= 14 * 24 for t in demo["tickets"])                                   # the last 14 days
    assert any(t.get("rating") for t in demo["tickets"]) and any(t.get("replies") for t in demo["tickets"])
    assert all(t["status"] == "Resolved" for t in demo["tickets"] if t.get("rating"))
    raw = " ".join([t["desc"] for t in demo["tickets"]] + [x["text"] for t in demo["tickets"] for x in t.get("replies", [])]
                   + [t["rating"]["comment"] for t in demo["tickets"] if t.get("rating")]
                   + [m.get("t") or "" for c in demo["chats"] for m in c["msgs"] + c["hist"]])
    assert not re.search(r"\+?\d[\d ()-]{6,}\d", raw) and "₸" not in raw                      # no phones, no amounts
    assert re.search(r"[әіңғүұқөһ]", raw) and re.search(r"[а-я]", raw) and re.search(r"[A-Za-z]{5}", raw)   # KK, RU and EN
    assert all(t["uid"][-3] == "9" for t in demo["tickets"])                                   # fictional numbers 9xx
    chats = Counter(c["status"] for c in demo["chats"])
    assert 2 <= chats["wait"] <= 3 and 1 <= chats["closed"] <= 2
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Ticket)) in range(20, 26)
        assert db.scalar(select(func.count()).select_from(Ticket).where(Ticket.is_seed.is_(True))) == \
            db.scalar(select(func.count()).select_from(Ticket))                               # a fresh database: all demo


def test_seed_columns_are_added_to_an_old_table(client):
    """The production tables were created before is_seed and seed_key existed: start-up adds them, existing rows stay."""
    with engine.begin() as conn:
        for table in ("tickets", "chat_sessions"):
            conn.execute(text(f"DROP INDEX ix_{table}_seed_key"))
            conn.execute(text(f"ALTER TABLE {table} DROP COLUMN seed_key"))
            conn.execute(text(f"ALTER TABLE {table} DROP COLUMN is_seed"))
    assert sorted(add_seed_columns(engine)) == ["chat_sessions.is_seed", "chat_sessions.seed_key", "tickets.is_seed", "tickets.seed_key"]
    assert add_seed_columns(engine) == []
    with SessionLocal() as db:
        n = db.scalar(select(func.count()).select_from(Ticket))
        assert db.scalar(select(func.count()).select_from(Ticket).where(Ticket.is_seed.is_(False))) == n   # old rows: not demo
    added = seed.seed_all()                     # the old rows have no seed_key, so the demo tickets come again once
    assert added["demo tickets"] == len(seed.load_seed("demo")["tickets"]) and seed.seed_all() == {}


# ---------- API: who sees what, programme and year, filters ----------
def test_staff_sees_tickets_of_every_programme_student_only_own(client):
    staff = client.get("/api/tickets", headers=auth(token(client, "staff"))).json()
    assert {t["prog"] for t in staff} == set(programs())
    assert {t["year"] for t in staff} == {1, 2, 3, 4}
    zarina = next(t for t in staff if t["uid"] == "240402906")
    assert zarina["who"] == "Zarina" and zarina["prog"] == "0402" and zarina["year"] == 3
    kamshat = next(t for t in staff if t["uid"] == "250103176")
    assert (kamshat["prog"], kamshat["year"]) == ("0103", 3)
    sofia = client.get("/api/tickets", headers=auth(token(client, "240301912"))).json()
    assert len(sofia) == 3 and all(t["uid"] == "240301912" for t in sofia)


def test_ticket_filters(client):
    s = auth(token(client, "staff"))
    law = client.get("/api/tickets?prog=0402", headers=s).json()
    assert law and {t["uid"] for t in law} == {"240402906", "250402913"}
    first = client.get("/api/tickets?year=1", headers=s).json()
    assert {t["uid"] for t in first} == {"260501907", "260204911"}
    both = client.get("/api/tickets?prog=0204&year=4", headers=s).json()
    assert {t["uid"] for t in both} == {"230204904"}
    is3 = client.get("/api/tickets?prog=0103&year=3", headers=s).json()
    assert {t["uid"] for t in is3} == set(TEAM)                                   # the team, by their fixed profile
    assert client.get("/api/tickets?prog=0601&year=1", headers=s).json() == []
    for bad in ("prog=abc", "prog=12345", "year=0", "year=5"):
        assert client.get("/api/tickets?" + bad, headers=s).status_code == 422
    # a student's filter never shows anyone else
    mine = client.get("/api/tickets?prog=0402", headers=auth(token(client, "240301912"))).json()
    assert mine == []


def test_live_chats_have_programme_and_year(client):
    rows = client.get("/api/chat/sessions", headers=auth(token(client, "staff"))).json()
    waiting = [c for c in rows if c["status"] == "wait"]
    closed = [c for c in rows if c["status"] == "closed"]
    assert len(waiting) == 3 and len(closed) == 2
    assert {(c["who"], c["prog"], c["year"]) for c in waiting} == {("Yerassyl", "0501", 1), ("Miras", "0402", 2), ("Sofia", "0301", 3)}
    assert all(len(c["msgs"]) >= 4 for c in closed)
    g = auth(client.post("/api/auth/guest").json()["access_token"])
    mine = client.post("/api/chat/sessions", headers=g, json={"lang": "en"}).json()
    assert mine["prog"] is None and mine["year"] is None


def test_closed_status(client):
    s = auth(token(client, "staff"))
    r = client.patch("/api/tickets/10226", headers=s, json={"status": "Closed"})
    assert r.status_code == 200 and r.json()["status"] == "Closed"
    # only a resolved ticket can be rated
    assert client.post("/api/tickets/10226/rating", headers=auth(token(client, "240103009")), json={"stars": 4}).status_code == 409
