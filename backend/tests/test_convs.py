from sqlalchemy import delete, func, select

import seed
from db import SessionLocal
from models import Conversation, ConversationMessage, Event, Ticket
from tests.conftest import auth, token

ME = {"c": "row me", "h": '<div class="av" style="background:#2f6fd0;color:#fff">I</div><div class="bub">Where is room F305?</div>'}
BOT = {"c": "row", "h": '<div class="av">HD</div><div class="bub"><b class="t">F305</b>Block F, 3rd floor.</div>'}


def test_visitors_have_no_history(client):
    g = auth(client.post("/api/auth/guest").json()["access_token"])
    assert client.get("/api/convs", headers=g).status_code == 403
    assert client.post("/api/convs", headers=g, json={"cid": "c1", "msgs": [ME]}).status_code == 403
    assert client.delete("/api/me/history", headers=g).status_code == 403
    assert client.get("/api/me/summary", headers=g).status_code == 403
    assert client.get("/api/convs").status_code == 401


def test_own_conversations_only(client):
    a = auth(token(client, "250103176"))
    seeded = client.get("/api/convs", headers=a).json()
    assert len(seeded) == 3 and all(c["msgs"] for c in seeded)
    b = auth(token(client, "240103028"))
    assert {c["id"] for c in client.get("/api/convs", headers=b).json()}.isdisjoint({c["id"] for c in seeded})
    cid = seeded[0]["id"]
    # someone else's conversation: not found for reading by id, continuing and deleting
    assert client.post(f"/api/convs/{cid}/messages", headers=b, json={"msgs": [ME]}).status_code == 404
    assert client.delete(f"/api/convs/{cid}", headers=b).status_code == 404
    # staff do not see students' conversations either: they have their own (Test assistant)
    s = auth(token(client, "staff"))
    assert client.get("/api/convs", headers=s).json() == []
    assert client.delete(f"/api/convs/{cid}", headers=s).status_code == 404
    assert len(client.get("/api/convs", headers=a).json()) == 3


def test_start_continue_search_delete(client):
    a = auth(token(client, "240103028"))
    r = client.post("/api/convs", headers=a, json={"cid": "c1796-new", "msgs": [ME]})
    assert r.status_code == 201 and r.json()["msgs"][0]["t"] == "Where is room F305?"
    r = client.post("/api/convs/c1796-new/messages", headers=a, json={"msgs": [BOT]})
    assert [m["c"] for m in r.json()["msgs"]] == ["row me", "row"]
    lst = client.get("/api/convs", headers=a).json()
    assert lst[0]["id"] == "c1796-new"                                          # newest first
    assert [c["id"] for c in client.get("/api/convs?q=f305", headers=a).json()] == ["c1796-new"]
    assert client.get("/api/convs?q=nothing-like-this", headers=a).json() == []
    assert client.delete("/api/convs/c1796-new", headers=a).status_code == 200
    assert client.delete("/api/convs/c1796-new", headers=a).status_code == 404
    assert client.post("/api/convs", headers=a, json={"cid": "../x", "msgs": [ME]}).status_code == 422


def test_html_is_sanitized(client):
    a = auth(token(client, "240103028"))
    evil = {"c": "row", "h": '<div class="bub" onclick="steal()">Hi<script>alert(1)</script><img src=x onerror=alert(1)>'
                              '<a href="javascript:alert(1)">x</a><span style="background:url(//evil)">y</span></div>'}
    h = client.post("/api/convs", headers=a, json={"cid": "evil", "msgs": [evil]}).json()["msgs"][0]["h"]
    for bad in ("script", "onclick", "onerror", "<img", "javascript:", "url(", "<a "):
        assert bad not in h
    assert "Hi" in h
    assert client.post("/api/convs", headers=a, json={"cid": "evil2", "msgs": [{"c": "row\" onmouseover=\"x", "h": "x"}]}).status_code == 422


def test_limits_30_conversations_and_150_messages(client):
    a = auth(token(client, "240103009"))
    for i in range(31):
        client.post("/api/convs", headers=a, json={"cid": f"c{i:03d}", "msgs": [ME]})
    ids = [c["id"] for c in client.get("/api/convs", headers=a).json()]
    assert len(ids) == 30 and "c030" in ids
    r = client.post("/api/convs/c030/messages", headers=a, json={"msgs": [BOT] * 150})
    assert len(r.json()["msgs"]) == 150 and r.json()["msgs"][0]["c"] == "row"


def test_delete_history_keeps_tickets_and_anonymises_the_log(client):
    a = auth(token(client, "240103004"))
    client.post("/api/events", headers=a, json={"kind": "fb", "up": False, "question": "q", "answer": "a"})
    client.post("/api/events", headers=a, json={"kind": "q", "intent": "reg"})
    other = auth(token(client, "250103176"))
    client.post("/api/events", headers=other, json={"kind": "fb", "up": True, "question": "q", "answer": "a"})
    before = client.get("/api/me/summary", headers=a).json()
    assert before["convs"] == 3 and before["ratings"] == 2 and before["questions"] >= 1      # 1 seeded rating + 1 new
    tickets_before = client.get("/api/tickets", headers=a).json()
    r = client.delete("/api/me/history", headers=a)
    assert r.status_code == 200 and r.json() == {"convs": 3, "ratings": 2}
    assert client.get("/api/me/summary", headers=a).json() == {"convs": 0, "msgs": 0, "ratings": 0, "questions": 0}
    assert client.get("/api/tickets", headers=a).json() == tickets_before and len(tickets_before) == 1      # tickets stay
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Event).where(Event.kind == "q", Event.intent == "reg")) >= 10  # counts kept
        assert db.scalar(select(func.count()).select_from(Ticket)) == 8 + len(seed.load_seed("demo")["tickets"])
    # other users are not touched
    assert client.get("/api/me/summary", headers=other).json()["convs"] == 3
    assert client.get("/api/me/summary", headers=other).json()["ratings"] >= 2


def test_conversations_seeded_on_their_own(client):
    with SessionLocal() as db:
        db.execute(delete(ConversationMessage))
        db.execute(delete(Conversation))
        db.commit()
    assert seed.seed_all() == {"conversations": 10}
    assert seed.seed_all() == {}


def test_a_conversation_created_by_a_parallel_request_gets_the_rows(client, monkeypatch):
    """Two requests starting the same conversation at once: the second adds its rows instead of failing (unique owner + cid)."""
    from routers import convs as convs_router
    a = auth(token(client, "240103028"))
    assert client.post("/api/convs", headers=a, json={"cid": "race", "msgs": [ME]}).status_code == 201
    real, calls = convs_router.find_own, []

    def not_yet(db, user, cid):                     # the first look misses the row, as it would while the other request commits
        calls.append(1)
        return None if len(calls) == 1 else real(db, user, cid)
    monkeypatch.setattr(convs_router, "find_own", not_yet)
    r = client.post("/api/convs", headers=a, json={"cid": "race", "msgs": [BOT]})
    assert r.status_code == 201 and [m["c"] for m in r.json()["msgs"]] == ["row me", "row"]
    assert [c["id"] for c in client.get("/api/convs", headers=a).json()].count("race") == 1
