"""POST /api/admin/reset-demo: delete what was created by hand, restore the demo data."""
from sqlalchemy import func, select, update

import seed
from db import SessionLocal
from models import ChatMessage, ChatSession, Conversation, Event, Ticket, User
from tests.conftest import auth, token

URL = "/api/admin/reset-demo"
OK = {"confirm": "RESET"}
N_FIRST, N_DEMO = 8, len(seed.load_seed("demo")["tickets"])
N_CHATS = len(seed.load_seed("demo")["chats"])


def _count(model, *where) -> int:
    with SessionLocal() as db:
        return db.scalar(select(func.count()).select_from(model).where(*where))


def _state():
    with SessionLocal() as db:
        tickets = sorted((t.id, t.seed_key or "", t.status, len(t.replies or []), bool(t.rating)) for t in db.scalars(select(Ticket)))
        chats = sorted((c.seed_key or "", c.status, len(c.messages)) for c in db.scalars(select(ChatSession)))
        users = sorted((u.login, u.password_hash) for u in db.scalars(select(User)))
    return tickets, chats, users, _count(Conversation), _count(Event)


def _mess_up(client):
    """What a day of demos and checks leaves behind: new tickets, a live chat, conversations, ratings, changed demo tickets."""
    staff, student = auth(token(client, "staff")), auth(token(client, "240103028"))
    made = [client.post("/api/tickets", headers=student, json={"office": "IT Support", "desc": f"test {i}"}).json()["n"] for i in range(3)]
    client.post("/api/chat/sessions", headers=student, json={"lang": "en", "hist": [{"me": True, "t": "help"}]})
    client.post("/api/convs", headers=student, json={"cid": "c-test", "msgs": [{"c": "row me", "h": '<div class="bub">hi</div>'}]})
    client.post("/api/events", headers=student, json={"kind": "q", "intent": "fb", "text": "something new"})
    client.patch("/api/tickets/10226", headers=staff, json={"status": "Resolved", "reply": "Done"})
    sofia = client.get("/api/tickets", headers=auth(token(client, "240301912"))).json()
    open_demo = next(t for t in sofia if t["status"] == "Open")["n"]
    client.patch(f"/api/tickets/{open_demo}", headers=staff, json={"status": "Closed"})
    return made, open_demo


def test_only_staff_with_confirmation(client):
    before = _state()
    assert client.post(URL, json=OK).status_code == 401
    for who in ("240103028", "240402906"):
        r = client.post(URL, headers=auth(token(client, who)), json=OK)
        assert r.status_code == 403 and r.json() == {"error": "forbidden"}
    g = auth(client.post("/api/auth/guest").json()["access_token"])
    assert client.post(URL, headers=g, json=OK).status_code == 403
    staff = auth(token(client, "staff"))
    for body in (None, {}, {"confirm": "reset"}, {"confirm": "yes"}, {"something": "RESET"}):
        r = client.post(URL, headers=staff, json=body) if body is not None else client.post(URL, headers=staff)
        assert r.status_code == 400 and r.json() == {"error": "confirm_required"}, body
    assert _state() == before                                       # nothing happened


def test_reset_deletes_handmade_and_restores_demo(client):
    clean = _state()
    made, open_demo = _mess_up(client)
    assert _state() != clean
    r = client.post(URL, headers=auth(token(client, "staff")), json=OK)
    assert r.status_code == 200
    out = r.json()
    assert out["deleted"]["tickets"] == 3 and out["deleted"]["chats"] == 1 and out["marked"] == 0
    assert out["restored"] == {"tickets": N_FIRST + N_DEMO, "chats": N_CHATS, "conversations": clean[3], "events": clean[4]}
    assert out["deleted"]["conversations"] == clean[3] + 1 and out["deleted"]["events"] == clean[4] + 1
    after = _state()
    assert after == clean                                            # the same tickets (numbers, status, replies), chats, users
    with SessionLocal() as db:
        assert all(db.get(Ticket, n) is None for n in made)
        assert db.get(Ticket, 10226).status == "Open" and db.get(Ticket, 10226).replies == []
        assert db.get(Ticket, open_demo).status == "Open"
        assert db.scalar(select(func.count()).select_from(Ticket).where(Ticket.is_seed.is_(False))) == 0
        assert db.scalar(select(func.count()).select_from(ChatSession).where(ChatSession.owner == "240103028")) == 0
    # users and passwords are untouched: everyone still signs in
    for login in ("240103028", "240402906", "staff"):
        assert client.post("/api/auth/login", json={"login": login, "password": "demo123"}).status_code == 200


def test_second_reset_gives_the_same_result(client):
    _mess_up(client)
    staff = auth(token(client, "staff"))
    first = client.post(URL, headers=staff, json=OK).json()
    s1 = _state()
    second = client.post(URL, headers=staff, json=OK).json()
    assert _state() == s1
    assert second["deleted"]["tickets"] == 0 and second["deleted"]["chats"] == 0
    assert second["restored"] == first["restored"]
    # numbering continues after the demo tickets
    t = client.post("/api/tickets", headers=auth(token(client, "240103028")), json={"office": "Finance", "desc": "after"}).json()
    assert t["n"] > max(x[0] for x in s1[0])


def test_first_demo_tickets_without_marker_are_kept_and_marked(client):
    """In production the eight first-demo tickets have no is_seed: the same ticket is marked and restored, a different ticket
    that happens to have the number is deleted and the demo ticket comes back under its number."""
    with SessionLocal() as db:
        db.execute(update(Ticket).where(Ticket.seed_key.like("t%")).values(is_seed=False, seed_key=None))
        db.execute(update(Ticket).where(Ticket.id == 10229).values(description="Something else entirely", status="Closed"))
        db.execute(update(Ticket).where(Ticket.id == 10227).values(status="Resolved", replies=[]))
        db.commit()
    out = client.post(URL, headers=auth(token(client, "staff")), json=OK).json()
    assert out["marked"] == 7 and out["deleted"]["tickets"] == 1
    with SessionLocal() as db:
        firsts = {t.id: t for t in db.scalars(select(Ticket).where(Ticket.id.between(10224, 10231)))}
        assert sorted(firsts) == list(range(10224, 10232)) and all(t.is_seed and t.seed_key == f"t{t.id}" for t in firsts.values())
        assert firsts[10229].description.startswith("How do I apply for a dormitory") and firsts[10229].status == "Resolved"
        assert firsts[10227].status == "In progress" and len(firsts[10227].replies) == 1


def test_up_to_30_closed_chats_are_listed(client):
    with SessionLocal() as db:
        for i in range(35):
            s = ChatSession(owner="240103028", owner_role="student", who="Imangali", status="closed", hist=[])
            s.messages = [ChatMessage(kind="s", author="240103028", text=f"q{i}")]
            db.add(s)
        db.commit()
    rows = client.get("/api/chat/sessions", headers=auth(token(client, "staff"))).json()
    assert sum(c["status"] == "closed" for c in rows) == 30
    assert sum(c["status"] == "wait" for c in rows) == 3


def test_dates_are_counted_from_today_again(client):
    from datetime import datetime, timedelta, timezone
    long_ago = datetime(2020, 1, 1, tzinfo=timezone.utc)
    with SessionLocal() as db:
        db.execute(update(Ticket).values(created_at=long_ago, updated_at=long_ago))
        db.commit()
    client.post(URL, headers=auth(token(client, "staff")), json=OK)
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        for t in db.scalars(select(Ticket)):
            at = t.created_at if t.created_at.tzinfo else t.created_at.replace(tzinfo=timezone.utc)
            assert now - timedelta(days=15) < at <= now, (t.id, at)
        alikhan = db.scalar(select(Ticket).where(Ticket.seed_key == "demo-t-909-1"))   # 3 hours ago in demo.json
        created = alikhan.created_at if alikhan.created_at.tzinfo else alikhan.created_at.replace(tzinfo=timezone.utc)
        assert abs((now - created) - timedelta(hours=3)) < timedelta(minutes=5)
