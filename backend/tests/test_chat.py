import pytest
from starlette.websockets import WebSocketDisconnect

from tests.conftest import auth, token


def recv_session(ws):
    """The next "session" event (ticket events may come in between)."""
    while True:
        m = ws.receive_json()
        if m["type"] == "session":
            return m
        assert m["type"] != "error", m


def test_two_clients_get_each_others_messages(client):
    student, staff = token(client, "240103004"), token(client, "staff")
    s = client.post("/api/chat/sessions", headers=auth(student),
                    json={"lang": "ru", "hist": [{"me": True, "t": "Не могу войти в портал"}]}).json()
    assert s["status"] == "wait" and s["uid"] == "240103004" and s["who"] == "Kenan"
    with client.websocket_connect(f"/ws/chat?token={student}") as ws_s, client.websocket_connect(f"/ws/chat?token={staff}") as ws_t:
        ws_s.send_json({"type": "ping"})
        assert ws_s.receive_json() == {"type": "pong"}

        ws_s.send_json({"type": "message", "session_id": s["id"], "text": "Я забыл пароль"})
        for ws in (ws_s, ws_t):
            m = recv_session(ws)
            assert m["message"]["by"] == "s" and m["message"]["t"] == "Я забыл пароль"

        ws_t.send_json({"type": "message", "session_id": s["id"], "text": "Откройте страницу входа"})
        for ws in (ws_s, ws_t):
            m = recv_session(ws)
            assert m["message"]["by"] == "t" and m["message"]["t"] == "Откройте страницу входа"
            # replying to a waiting chat joins it first
            assert [x["by"] for x in m["session"]["msgs"]] == ["s", "j", "t"]
            assert m["session"]["status"] == "active" and m["session"]["staff"] == "Help Desk Staff"

        ws_t.send_json({"type": "close", "session_id": s["id"]})
        assert recv_session(ws_s)["session"]["status"] == "closed"

    # stored in chat_messages: the REST history has everything
    hist = client.get(f"/api/chat/sessions/{s['id']}/messages", headers=auth(student)).json()
    assert [m["by"] for m in hist] == ["s", "j", "t", "x"]


def test_guest_can_chat_and_others_cannot_see_it(client):
    guest = client.post("/api/auth/guest").json()["access_token"]
    s = client.post("/api/chat/sessions", headers=auth(guest), json={"lang": "en"}).json()
    assert s["role"] == "guest"
    other = token(client, "250103176")
    assert client.get(f"/api/chat/sessions/{s['id']}/messages", headers=auth(other)).status_code == 404
    with client.websocket_connect(f"/ws/chat?token={other}") as ws:
        ws.send_json({"type": "message", "session_id": s["id"], "text": "hi"})
        assert ws.receive_json()["error"] == "not_found"
        ws.send_json({"type": "join", "session_id": s["id"]})
        assert ws.receive_json()["error"] == "not_found"
    staff_list = client.get("/api/chat/sessions", headers=auth(token(client, "staff"))).json()
    assert s["id"] in [x["id"] for x in staff_list]
    assert client.get("/api/chat/sessions", headers=auth(other)).json() == []


def test_student_cannot_join(client):
    student = token(client, "240103028")
    s = client.post("/api/chat/sessions", headers=auth(student), json={"lang": "en"}).json()
    with client.websocket_connect(f"/ws/chat?token={student}") as ws:
        ws.send_json({"type": "join", "session_id": s["id"]})
        assert ws.receive_json()["error"] == "forbidden"


def test_ws_rejects_bad_token_and_foreign_origin(client):
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/chat?token=forged") as ws:
            ws.receive_json()
    t = token(client, "staff")
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/ws/chat?token={t}", headers={"Origin": "https://evil.example"}) as ws:
            ws.receive_json()
    with client.websocket_connect(f"/ws/chat?token={t}", headers={"Origin": "https://ai-helpdesk-v2.netlify.app"}) as ws:
        ws.send_json({"type": "ping"})
        assert ws.receive_json()["type"] == "pong"


def test_ticket_events_reach_staff_in_real_time(client):
    staff, student = token(client, "staff"), token(client, "240103028")
    with client.websocket_connect(f"/ws/chat?token={staff}") as ws:
        r = client.post("/api/tickets", headers=auth(student), json={"office": "Finance", "desc": "Receipt"})
        m = ws.receive_json()
        assert m["type"] == "ticket" and m["ticket"]["n"] == r.json()["n"]
