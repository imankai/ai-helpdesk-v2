import json

from sqlalchemy import delete, func, select

import seed
from db import SessionLocal
from models import Event
from tests.conftest import auth, token


def guest(client):
    return auth(client.post("/api/auth/guest").json()["access_token"])


def test_any_user_can_log_questions_and_rate(client):
    for h in (guest(client), auth(token(client, "240103028")), auth(token(client, "staff"))):
        assert client.post("/api/events", headers=h, json={"kind": "q", "intent": "reg"}).status_code == 201
        r = client.post("/api/events", headers=h, json={"kind": "fb", "up": True, "question": "q", "answer": "a"})
        assert r.status_code == 201 and r.json()["v"] is True and "owner" not in r.json() and "uid" not in r.json()
    assert client.post("/api/events", json={"kind": "q", "intent": "reg"}).status_code == 401


def test_event_validation(client):
    h = auth(token(client, "240103028"))
    assert client.post("/api/events", headers=h, json={"kind": "q"}).status_code == 422                 # no intent
    assert client.post("/api/events", headers=h, json={"kind": "fb", "question": "x"}).status_code == 422  # no vote
    assert client.post("/api/events", headers=h, json={"kind": "ai", "result": "maybe"}).status_code == 422
    assert client.post("/api/events", headers=h, json={"kind": "login"}).status_code == 422


def test_personal_data_is_removed_from_stored_texts(client):
    h = auth(token(client, "240103028"))
    r = client.post("/api/events", headers=h, json={"kind": "q", "intent": "fb", "text": "my ID is 240103028, write to me@example.com"})
    assert "240103028" not in r.json()["t"] and "me@example.com" not in r.json()["t"]


def test_only_the_author_can_change_a_rating(client):
    a = auth(token(client, "240103028"))
    eid = client.post("/api/events", headers=a, json={"kind": "fb", "up": True, "question": "q", "answer": "a"}).json()["id"]
    for other in (auth(token(client, "250103176")), guest(client), auth(token(client, "staff"))):
        assert client.patch(f"/api/events/{eid}", headers=other, json={"comment": "hacked"}).status_code == 404
    r = client.patch(f"/api/events/{eid}", headers=a, json={"up": False, "comment": "The hours are wrong"})
    assert r.status_code == 200 and r.json()["v"] is False and r.json()["c"] == "The hours are wrong"
    # a visitor can change the rating made with the same token
    g = guest(client)
    gid = client.post("/api/events", headers=g, json={"kind": "fb", "up": False, "question": "q", "answer": "a"}).json()["id"]
    assert client.patch(f"/api/events/{gid}", headers=g, json={"comment": "ok"}).status_code == 200


def test_staff_list_without_names_or_ids_and_review(client):
    s = auth(token(client, "staff"))
    for h in (guest(client), auth(token(client, "240103028"))):
        assert client.get("/api/events", headers=h).status_code == 403
        assert client.get("/api/analytics", headers=h).status_code == 403
        assert client.post("/api/events/1/review", headers=h).status_code == 403
    rows = client.get("/api/events", headers=s).json()
    assert len(rows) == 63                                                       # the demo log
    raw = json.dumps(rows)
    assert "uid" not in raw and "owner" not in raw and "240103004" not in raw and "250103176" not in raw
    todo = [e for e in rows if e["k"] == "fb" and e.get("v") is False and e.get("q") and "rev" not in e]
    assert len(todo) == 3
    r = client.post(f"/api/events/{todo[0]['id']}/review", headers=s)
    assert r.status_code == 200 and r.json()["rev"] > 0
    assert client.post("/api/events/999999/review", headers=s).status_code == 404


def test_analytics_is_aggregated_only(client):
    s = auth(token(client, "staff"))
    client.post("/api/events", headers=auth(token(client, "240103028")), json={"kind": "ai", "result": "answer"})
    a = client.get("/api/analytics", headers=s).json()
    assert a["questions"] == 40 and a["by_intent"]["reg"] == 9 and a["escalations"] == 5 and a["ai"]["answer"] == 1
    assert {"text": "Is there a summer school this year?", "count": 2} in a["unanswered"]
    assert a["review"] == {"open": 3, "done": 1}
    raw = json.dumps(a)
    assert "24010" not in raw and "uid" not in raw and "owner" not in raw and "Kenan" not in raw
    assert client.get("/api/analytics?period=today", headers=s).status_code == 200
    assert client.get("/api/analytics?period=year", headers=s).status_code == 422


def test_events_table_seeded_on_its_own(client):
    with SessionLocal() as db:
        db.execute(delete(Event))
        db.commit()
    assert seed.seed_all() == {"events": 63}
    assert seed.seed_all() == {}
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Event)) == 63
