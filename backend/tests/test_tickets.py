from seed import load_seed
from tests.conftest import auth, token


def test_student_sees_only_own_tickets(client):
    r = client.get("/api/tickets", headers=auth(token(client, "250107901")))
    assert r.status_code == 200
    mine = r.json()
    assert {t["n"] for t in mine} == {10230, 10224} and all(t["uid"] == "250107901" for t in mine)
    staff = client.get("/api/tickets", headers=auth(token(client, "staff"))).json()
    assert len(staff) == 8 + len(load_seed("demo")["tickets"])


def test_student_cannot_set_another_student_id(client):
    t = token(client, "240103028")
    r = client.post("/api/tickets", headers=auth(t), json={
        "office": "Registrar", "desc": "Need a certificate", "student_id": "250103176", "uid": "250103176", "who": "Kamshat"})
    assert r.status_code == 201
    created = r.json()
    assert created["uid"] == "240103028" and created["who"] == "Imangali" and created["status"] == "Open"
    assert created["n"] > max(x["n"] for x in client.get("/api/tickets", headers=auth(token(client, "staff"))).json() if x["n"] != created["n"])
    other = client.get("/api/tickets", headers=auth(token(client, "250103176"))).json()
    assert created["n"] not in {x["n"] for x in other}


def test_ticket_validation(client):
    t = token(client, "240103028")
    assert client.post("/api/tickets", headers=auth(t), json={"office": "Kitchen", "desc": "x"}).status_code == 422
    assert client.post("/api/tickets", headers=auth(t), json={"office": "Finance", "desc": ""}).status_code == 422
    r = client.post("/api/tickets", headers=auth(t), json={"office": "IT Support", "desc": "Wi-Fi",
                                                           "steps": {"t": "Wi-Fi", "l": ["Forget the network", "Reconnect"]}})
    assert r.status_code == 201 and r.json()["steps"]["l"] == ["Forget the network", "Reconnect"]


def test_staff_cannot_create_ticket(client):
    r = client.post("/api/tickets", headers=auth(token(client, "staff")), json={"office": "Finance", "desc": "x"})
    assert r.status_code == 403


def test_student_cannot_patch_staff_can(client):
    student = token(client, "240103009")
    r = client.patch("/api/tickets/10226", headers=auth(student), json={"status": "Resolved"})
    assert r.status_code == 403
    staff = token(client, "staff")
    r = client.patch("/api/tickets/10226", headers=auth(staff), json={"reply": "Ready tomorrow.", "priority": "high"})
    assert r.status_code == 200
    t = r.json()
    assert t["status"] == "In progress" and t["priority"] == "high" and t["replies"][-1]["text"] == "Ready tomorrow."
    r = client.patch("/api/tickets/10226", headers=auth(staff), json={"status": "Resolved"})
    assert r.json()["status"] == "Resolved"
    assert client.patch("/api/tickets/10226", headers=auth(staff), json={"status": "Done"}).status_code == 422
    assert client.patch("/api/tickets/1", headers=auth(staff), json={"status": "Open"}).status_code == 404
    # the student sees the change
    mine = client.get("/api/tickets", headers=auth(student)).json()
    assert next(x for x in mine if x["n"] == 10226)["status"] == "Resolved"


def test_rating_only_by_author_of_resolved_ticket(client):
    assert client.post("/api/tickets/10229/rating", headers=auth(token(client, "250103176")), json={"stars": 5}).status_code == 404
    t = token(client, "240103028")
    r = client.post("/api/tickets/10229/rating", headers=auth(t), json={"stars": 4, "comment": "Thanks"})
    assert r.status_code == 200 and r.json()["rating"]["stars"] == 4
    assert client.post("/api/tickets/10229/rating", headers=auth(t), json={"stars": 1}).status_code == 409
