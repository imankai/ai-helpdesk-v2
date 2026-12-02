"""Knowledge base (US16): FAQ, offices, events, clubs, teachers and campus places, with versions.

GET  /api/kb                    any token (visitors too): published entries with their active version; staff: all entries with
                                every version and the log
POST /api/kb                    staff: new entry (published at once)
PUT  /api/kb/{id}               staff: edit; a new version is added only when something changed
POST /api/kb/{id}/archive       staff
POST /api/kb/{id}/restore       staff
POST /api/kb/{id}/rollback      staff: the active version becomes the previous one
Every create and edit adds a version with its author and date; archive, restore and rollback add a log entry with author and
date. An entry is saved (and so published) only with a title and a text in EN, KK and RU. The rules are the same as in the
front end (ui.js kbX): no phone numbers anywhere; places and rooms must be on the campus map.
"""
import re
import time
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from db import get_db
from models import KbEntry, KbLog, KbVersion, utcnow
from schemas import ms
from security import CurrentUser, current_user, require_roles
from seed import load_seed

router = APIRouter(prefix="/api/kb", tags=["knowledge base"])

LANGS = ("en", "kk", "ru")
MAP = load_seed("map")
ON_MAP = set(MAP["ids"]) | set(MAP["places"])
OFFICES = set(MAP["offices"])
PHONE_RE = re.compile(r"\+?\d[\d ()-]{6,}\d")
MAIL_RE = re.compile(r"^[a-z0-9._-]+@university\.demo$", re.I)
TIME_RE = re.compile(r"^\d{2}:\d{2}$")
COURSE_RE = re.compile(r"^[A-Z]{2,4}\d{3}$")


class KbIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    kind: str = Field(max_length=16)
    cat: str = Field(max_length=16)
    src: str = Field(max_length=16)
    q: dict[str, list[str]] = Field(description="EN / KK / RU: the title first, then other wordings")
    a: dict[str, str]
    x: dict | None = None


class KbRuleError(Exception):
    def __init__(self, code: str, **extra):
        self.code, self.extra = code, extra


def _place(v) -> str | None:
    v = str(v or "").strip()
    return v.lower() if v.lower() in MAP["places"] else v.upper() if v.upper() in ON_MAP else None


def _hhmm(a, b) -> bool:
    return isinstance(a, str) and isinstance(b, str) and bool(TIME_RE.match(a)) and bool(TIME_RE.match(b)) and a < b


def _weekday(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 6


def check_entry(body: KbIn) -> dict:
    """-> clean content {kind, cat, src, q, a, x}; raises KbRuleError with the code of the front-end message."""
    if body.kind not in MAP["kinds"] or body.cat not in MAP["cats"] or body.src not in MAP["srcs"]:
        raise KbRuleError("kb_bad_field")
    q = {l: [s.strip()[:300] for s in body.q.get(l, []) if isinstance(s, str) and s.strip()][:20] for l in LANGS}
    a = {l: str(body.a.get(l) or "").strip()[:4000] for l in LANGS}
    missing = [l for l in LANGS if not q[l] or not a[l]]
    if missing:
        raise KbRuleError("kb_missing_lang", languages=missing)
    xin = body.x if isinstance(body.x, dict) else {}
    # as in the front end: titles, texts and a club's organiser (dates and times are not phone numbers)
    texts = [" ".join(q[l]) + " " + a[l] for l in LANGS] + ([str(xin.get("who") or "")] if body.kind == "club" else [])
    if any(PHONE_RE.search(t) for t in texts):
        raise KbRuleError("kb_phone")
    x = None
    if body.kind == "event":
        when = {}
        if "date" in xin:
            try:
                date.fromisoformat(str(xin["date"]))
            except ValueError:
                raise KbRuleError("kb_date")
            if not re.match(r"^\d{4}-\d{2}-\d{2}$", str(xin["date"])):
                raise KbRuleError("kb_date")
            when = {"date": xin["date"]}
        elif _weekday(xin.get("wd")):
            when = {"wd": xin["wd"]}                       # the next such weekday (seed events)
        elif isinstance(xin.get("rel"), int) and -366 <= xin["rel"] <= 366:
            when = {"rel": xin["rel"]}                     # days from today (seed events)
        else:
            raise KbRuleError("kb_date")
        if not _hhmm(xin.get("a"), xin.get("b")):
            raise KbRuleError("kb_date")
        place = _place(xin.get("place"))
        if not place:
            raise KbRuleError("kb_place")
        x = {**when, "a": xin["a"], "b": xin["b"], "place": place}
    elif body.kind == "club":
        if not _weekday(xin.get("wd")) or not _hhmm(xin.get("a"), xin.get("b")):
            raise KbRuleError("kb_time")
        place = _place(xin.get("place"))
        if not place:
            raise KbRuleError("kb_place")
        who = str(xin.get("who") or "").strip()[:100]
        if not who:
            raise KbRuleError("kb_who")
        mail = str(xin.get("mail") or "").strip().lower()
        if not MAIL_RE.match(mail):
            raise KbRuleError("kb_mail")
        x = {"wd": xin["wd"], "a": xin["a"], "b": xin["b"], "place": place, "who": who, "mail": mail}
    elif body.kind == "teacher":
        courses = xin.get("courses")
        if not isinstance(courses, list) or not courses or not all(isinstance(c, str) and COURSE_RE.match(c) for c in courses):
            raise KbRuleError("kb_courses")
        mail = str(xin.get("mail") or "").strip().lower()
        if not MAIL_RE.match(mail):
            raise KbRuleError("kb_mail")
        room = str(xin.get("room") or "").strip().upper()
        if room not in OFFICES:
            raise KbRuleError("kb_room")
        oh = xin.get("oh")
        if not isinstance(oh, list) or not oh or not all(
                isinstance(h, dict) and _weekday(h.get("d")) and _hhmm(h.get("a"), h.get("b")) for h in oh):
            raise KbRuleError("kb_oh")
        x = {"courses": list(dict.fromkeys(courses)), "mail": mail, "room": room,
             "oh": [{"d": h["d"], "a": h["a"], "b": h["b"]} for h in oh]}
    return {"kind": body.kind, "cat": body.cat, "src": body.src, "q": q, "a": a, "x": x}


def rule_error(e: KbRuleError) -> JSONResponse:
    return JSONResponse({"error": e.code, **e.extra}, status_code=422)


# ---------- serialisation: the same shape as st.kb in the front end ----------
def version_out(v: KbVersion) -> dict:
    o = {"n": v.n, "act": v.act, "by": v.author, "at": ms(v.created_at), "cat": v.cat, "src": v.src, "q": v.q, "a": v.a}
    if v.x:
        o["x"] = v.x
    return o


def log_out(g: KbLog) -> dict:
    o = {"act": g.act, "by": g.author, "at": ms(g.created_at)}
    if g.from_n is not None:
        o["from"], o["to"] = g.from_n, g.to_n
    return o


def entry_out(e: KbEntry, full: bool) -> dict:
    vers = e.versions if full else [v for v in e.versions if v.n == e.vn]
    return {"id": e.id, "kind": e.kind, "intent": e.intent, "status": e.status, "vn": e.vn,
            "vers": [version_out(v) for v in vers], "log": [log_out(g) for g in e.log] if full else []}


def _load(db: Session, kid: str, lock: bool = False) -> KbEntry:
    """lock: the entry row is locked until commit (SELECT … FOR UPDATE on PostgreSQL; SQLite ignores it and writes one at a time),
    so two staff members saving the same entry at once get versions n and n+1 instead of a clash."""
    q = select(KbEntry).where(KbEntry.id == kid).options(selectinload(KbEntry.versions), selectinload(KbEntry.log))
    if lock:
        q = q.with_for_update(of=KbEntry)
    e = db.scalar(q)
    if e is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not_found")
    return e


def _active(e: KbEntry) -> KbVersion:
    return next(v for v in e.versions if v.n == e.vn)


# ---------- endpoints ----------
@router.get("", summary="Knowledge base: published entries (staff: all, with history)")
def list_kb(db: Session = Depends(get_db), user: CurrentUser = Depends(current_user)) -> list[dict]:
    q = select(KbEntry).options(selectinload(KbEntry.versions), selectinload(KbEntry.log)).order_by(KbEntry.position, KbEntry.created_at)
    staff = user.role == "staff"
    if not staff:
        q = q.where(KbEntry.status == "published")
    return [entry_out(e, staff) for e in db.scalars(q)]


@router.post("", status_code=status.HTTP_201_CREATED, summary="New entry (staff)",
             responses={422: {"description": "kb_missing_lang (with languages), kb_phone, kb_date, kb_place, kb_time, kb_who, kb_mail, kb_courses, kb_room, kb_oh"}})
def create_kb(body: KbIn, db: Session = Depends(get_db), user: CurrentUser = Depends(require_roles("staff"))):
    try:
        d = check_entry(body)
    except KbRuleError as e:
        return rule_error(e)
    kid = "kb" + str(int(time.time() * 1000))
    while db.get(KbEntry, kid) is not None:
        kid += "x"
    pos = (db.scalar(select(func.max(KbEntry.position))) or 0) + 1
    e = KbEntry(id=kid, kind=d["kind"], intent=None, status="published", vn=1, position=pos)
    e.versions = [KbVersion(n=1, act="create", author=user.name, cat=d["cat"], src=d["src"], q=d["q"], a=d["a"], x=d["x"])]
    db.add(e)
    db.commit()
    return entry_out(_load(db, kid), True)


@router.put("/{kid}", summary="Edit an entry (staff): a new version when something changed",
            responses={422: {"description": "as for POST /api/kb"}})
def edit_kb(kid: str, body: KbIn, db: Session = Depends(get_db), user: CurrentUser = Depends(require_roles("staff"))):
    _load(db, kid)                                  # 404 before the rules are checked
    try:
        d = check_entry(body)
    except KbRuleError as err:
        return rule_error(err)
    for _ in range(3):                              # a version number taken by a parallel save: read again and retry
        db.rollback()
        e = _load(db, kid, lock=True)
        cur = _active(e)
        if [cur.cat, cur.src, cur.q, cur.a, cur.x or None] == [d["cat"], d["src"], d["q"], d["a"], d["x"]] and d["kind"] == e.kind:
            break
        n = next_version(e)
        e.versions.append(KbVersion(n=n, act="edit", author=user.name, cat=d["cat"], src=d["src"], q=d["q"], a=d["a"], x=d["x"]))
        e.vn, e.kind, e.updated_at = n, d["kind"], utcnow()
        try:
            db.commit()
            break
        except IntegrityError:
            continue
    else:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "edit_conflict")
    return entry_out(_load(db, kid), True)


def next_version(e: KbEntry) -> int:
    return max(v.n for v in e.versions) + 1


def _status(db: Session, kid: str, user: CurrentUser, want: str, act: str) -> dict:
    e = _load(db, kid, lock=True)
    if e.status == want:
        raise HTTPException(status.HTTP_409_CONFLICT, "no_change")
    e.status, e.updated_at = want, utcnow()
    e.log.append(KbLog(act=act, author=user.name))
    db.commit()
    return entry_out(_load(db, kid), True)


@router.post("/{kid}/archive", summary="Archive an entry (staff)")
def archive_kb(kid: str, db: Session = Depends(get_db), user: CurrentUser = Depends(require_roles("staff"))) -> dict:
    return _status(db, kid, user, "archived", "archive")


@router.post("/{kid}/restore", summary="Publish an archived entry again (staff)")
def restore_kb(kid: str, db: Session = Depends(get_db), user: CurrentUser = Depends(require_roles("staff"))) -> dict:
    return _status(db, kid, user, "published", "restore")


@router.post("/{kid}/rollback", summary="Make the previous version active (staff)")
def rollback_kb(kid: str, db: Session = Depends(get_db), user: CurrentUser = Depends(require_roles("staff"))) -> dict:
    e = _load(db, kid, lock=True)
    prev = max((v.n for v in e.versions if v.n < e.vn), default=None)
    if prev is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "no_previous_version")
    e.log.append(KbLog(act="rollback", author=user.name, from_n=e.vn, to_n=prev))
    e.vn, e.updated_at = prev, utcnow()
    db.commit()
    return entry_out(_load(db, kid), True)
