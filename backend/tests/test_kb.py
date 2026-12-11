from sqlalchemy import delete, func, select

import seed
from db import SessionLocal
from models import KbEntry, KbLog, KbVersion, Ticket, User
from tests.conftest import auth, token

FAQ = {"kind": "faq", "cat": "it", "src": "it",
       "q": {"en": ["How do I print in the library?"], "kk": ["Кітапханада қалай басып шығарамын?"], "ru": ["Как распечатать в библиотеке?"]},
       "a": {"en": "Use the printers on the 1st floor.", "kk": "1-қабаттағы принтерлерді қолданыңыз.", "ru": "Пользуйтесь принтерами на 1-м этаже."}}
TEACHER = {"kind": "teacher", "cat": "acad", "src": "fac",
           "q": {"en": ["Aida Demo"], "kk": ["Аида Демо"], "ru": ["Аида Демо"]},
           "a": {"en": "Email first.", "kk": "Алдымен хат жазыңыз.", "ru": "Сначала напишите на почту."},
           "x": {"courses": ["INF451"], "mail": "a.demo@university.demo", "room": "E206", "oh": [{"d": 1, "a": "10:00", "b": "11:00"}]}}


def guest(client):
    return auth(client.post("/api/auth/guest").json()["access_token"])


def test_everyone_with_a_token_reads_published_entries(client):
    assert client.get("/api/kb").status_code == 401
    pub = client.get("/api/kb", headers=guest(client)).json()
    assert len(pub) == 55 and {e["kind"] for e in pub} == {"faq", "office", "event", "club", "teacher", "place"}
    e = next(x for x in pub if x["id"] == "reg")
    assert e["status"] == "published" and len(e["vers"]) == 1 and e["log"] == [] and set(e["vers"][0]["q"]) == {"en", "kk", "ru"}
    # the seed has no phone numbers in teacher entries and every entry in three languages
    assert all(all(v["a"][l] and v["q"][l] for l in ("en", "kk", "ru")) for x in pub for v in x["vers"])


def test_only_staff_can_change_the_kb(client):
    for h in (guest(client), auth(token(client, "240103028"))):
        assert client.post("/api/kb", headers=h, json=FAQ).status_code == 403
        assert client.put("/api/kb/reg", headers=h, json=FAQ).status_code == 403
        for act in ("archive", "restore", "rollback"):
            assert client.post(f"/api/kb/reg/{act}", headers=h).status_code == 403


def test_create_edit_versions_rollback(client):
    s = auth(token(client, "staff"))
    r = client.post("/api/kb", headers=s, json=FAQ)
    assert r.status_code == 201
    e = r.json()
    assert e["id"].startswith("kb") and e["vn"] == 1 and e["vers"][0]["by"] == "Help Desk Staff" and e["vers"][0]["act"] == "create"
    kid = e["id"]
    # the same content again: no new version
    assert client.put(f"/api/kb/{kid}", headers=s, json=FAQ).json()["vn"] == 1
    changed = {**FAQ, "a": {**FAQ["a"], "en": "Use the printers on the 2nd floor."}}
    e = client.put(f"/api/kb/{kid}", headers=s, json=changed).json()
    assert e["vn"] == 2 and [v["act"] for v in e["vers"]] == ["create", "edit"] and all(v["by"] and v["at"] for v in e["vers"])
    e = client.post(f"/api/kb/{kid}/rollback", headers=s).json()
    assert e["vn"] == 1 and e["log"][-1]["act"] == "rollback" and e["log"][-1]["from"] == 2 and e["log"][-1]["to"] == 1
    assert client.post(f"/api/kb/{kid}/rollback", headers=s).status_code == 409          # no older version
    # students see the active version only
    mine = next(x for x in client.get("/api/kb", headers=auth(token(client, "240103028"))).json() if x["id"] == kid)
    assert mine["vers"][0]["a"]["en"] == "Use the printers on the 1st floor." and len(mine["vers"]) == 1


def test_archive_hides_from_users_and_restore(client):
    s = auth(token(client, "staff"))
    e = client.post("/api/kb/hours/archive", headers=s).json()
    assert e["status"] == "archived" and e["log"][-1]["act"] == "archive" and e["log"][-1]["by"] == "Help Desk Staff"
    assert "hours" not in [x["id"] for x in client.get("/api/kb", headers=guest(client)).json()]
    assert "hours" in [x["id"] for x in client.get("/api/kb", headers=s).json()]
    assert client.post("/api/kb/hours/archive", headers=s).status_code == 409
    assert client.post("/api/kb/hours/restore", headers=s).json()["status"] == "published"
    assert client.post("/api/kb/nope/archive", headers=s).status_code == 404
    assert client.put("/api/kb/nope", headers=s, json=FAQ).status_code == 404


def test_publishing_needs_all_three_languages(client):
    s = auth(token(client, "staff"))
    no_kk = {**FAQ, "q": {**FAQ["q"], "kk": ["  "]}}
    r = client.post("/api/kb", headers=s, json=no_kk)
    assert r.status_code == 422 and r.json() == {"error": "kb_missing_lang", "languages": ["kk"]}
    no_ru_text = {**FAQ, "a": {"en": "x", "kk": "y"}}
    assert client.post("/api/kb", headers=s, json=no_ru_text).json() == {"error": "kb_missing_lang", "languages": ["ru"]}
    # an edit that drops a language is refused and the published version stays
    r = client.put("/api/kb/reg", headers=s, json=no_kk)
    assert r.status_code == 422
    assert next(x for x in client.get("/api/kb", headers=s).json() if x["id"] == "reg")["vn"] == 1


def test_teacher_entries_are_validated(client):
    s = auth(token(client, "staff"))
    assert client.post("/api/kb", headers=s, json=TEACHER).status_code == 201
    phone_text = {**TEACHER, "a": {**TEACHER["a"], "en": "Call +7 701 123 45 67."}}
    assert client.post("/api/kb", headers=s, json=phone_text).json()["error"] == "kb_phone"
    phone_name = {**TEACHER, "q": {**TEACHER["q"], "ru": ["Аида Демо 8 (727) 000-00-01"]}}
    assert client.post("/api/kb", headers=s, json=phone_name).json()["error"] == "kb_phone"
    for x, code in (({**TEACHER["x"], "room": "E101"}, "kb_room"),               # a classroom, not an office
                    ({**TEACHER["x"], "courses": ["Databases"]}, "kb_courses"),
                    ({**TEACHER["x"], "mail": "aida@gmail.com"}, "kb_mail"),
                    ({**TEACHER["x"], "oh": [{"d": 1, "a": "12:00", "b": "11:00"}]}, "kb_oh")):
        assert client.post("/api/kb", headers=s, json={**TEACHER, "x": x}).json()["error"] == code


def test_event_and_club_rules(client):
    s = auth(token(client, "staff"))
    ev = {**FAQ, "kind": "event", "cat": "life", "src": "ev", "x": {"date": "2026-12-20", "a": "10:00", "b": "12:00", "place": "library"}}
    assert client.post("/api/kb", headers=s, json=ev).status_code == 201
    assert client.post("/api/kb", headers=s, json={**ev, "x": {**ev["x"], "place": "Z999"}}).json()["error"] == "kb_place"
    assert client.post("/api/kb", headers=s, json={**ev, "x": {**ev["x"], "date": "2026-13-40"}}).json()["error"] == "kb_date"
    club = {**FAQ, "kind": "club", "cat": "life", "src": "clubs", "x": {"wd": 3, "a": "18:00", "b": "20:00", "place": "I209", "who": "", "mail": "c@university.demo"}}
    assert client.post("/api/kb", headers=s, json=club).json()["error"] == "kb_who"
    assert client.post("/api/kb", headers=s, json={**club, "x": {**club["x"], "who": "Club lead +7 777 1234567"}}).json()["error"] == "kb_phone"


def test_new_tables_are_seeded_on_a_non_empty_database_and_seeding_twice_adds_nothing(client):
    with SessionLocal() as db:                       # like production: users and tickets exist, the kb table is empty
        db.execute(delete(KbLog))
        db.execute(delete(KbVersion))
        db.execute(delete(KbEntry))
        db.commit()
    assert seed.seed_all() == {"kb_entries": 55}
    seed.init_db()
    seed.init_db()
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(KbEntry)) == 55
        assert db.scalar(select(func.count()).select_from(KbVersion)) == 55
        assert db.scalar(select(func.count()).select_from(User)) == len(seed.USERS)
        assert db.scalar(select(func.count()).select_from(Ticket)) == 8 + len(seed.load_seed("demo")["tickets"])


def test_cors_preflight_allows_put_for_the_site(client):
    r = client.options("/api/kb/reg", headers={"Origin": "https://ai-helpdesk-v2.netlify.app", "Access-Control-Request-Method": "PUT",
                                               "Access-Control-Request-Headers": "authorization,content-type"})
    assert r.status_code == 200 and "PUT" in r.headers["access-control-allow-methods"]


def test_a_version_number_taken_by_a_parallel_save_is_retried(client, monkeypatch):
    """Two staff members saving the same entry at once: the second save must not fail with a server error."""
    from routers import kb as kb_router
    s = auth(token(client, "staff"))
    real, calls = kb_router.next_version, []

    def stale(e):                                   # the first attempt picks a number that already exists, as a racing save would
        calls.append(1)
        return 1 if len(calls) == 1 else real(e)
    monkeypatch.setattr(kb_router, "next_version", stale)
    changed = {**FAQ, "kind": "faq", "cat": "reg", "src": "reg", "a": {**FAQ["a"], "en": "Changed text."}}
    r = client.put("/api/kb/reg", headers=s, json=changed)
    assert r.status_code == 200 and r.json()["vn"] == 2 and [v["n"] for v in r.json()["vers"]] == [1, 2] and len(calls) == 2
