"""Question log and feedback (Analytics, the staff Review queue).

POST  /api/events                any token: a question log entry (q), a Helpful / Not helpful rating (fb), an AI result (ai)
                                 or a "Talk to staff" escalation (esc)
PATCH /api/events/{id}           the author of a rating: change the vote or add a comment
GET   /api/events                staff: the entries without their author (no names, no IDs), for Analytics and Review
POST  /api/events/{id}/review    staff: mark a "Not helpful" rating as reviewed
GET   /api/analytics             staff: aggregated counts only, never names or IDs
E-mail addresses and long numbers (student IDs) are removed from stored texts.
"""
import re
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from db import get_db
from models import Event, utcnow
from schemas import ms
from security import CurrentUser, current_user, require_roles

router = APIRouter(tags=["events and feedback"])

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
LONGNUM_RE = re.compile(r"\d{6,}")
MAX_LIST = 5000


def scrub(s: str | None, n: int) -> str | None:
    if s is None:
        return None
    s = LONGNUM_RE.sub("…", EMAIL_RE.sub("…", s)).strip()[:n]
    return s or None


class EventIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    kind: Literal["q", "fb", "ai", "esc"]
    intent: str | None = Field(default=None, max_length=64)
    text: str | None = Field(default=None, max_length=500)
    up: bool | None = None
    question: str | None = Field(default=None, max_length=2000)
    answer: str | None = Field(default=None, max_length=4000)
    comment: str | None = Field(default=None, max_length=1000)
    result: Literal["answer", "unknown", "fallback"] | None = None


class EventPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    up: bool | None = None
    comment: str | None = Field(default=None, max_length=1000)


def event_out(e: Event) -> dict:
    """The shape of st.events in the front end, without the author: {id, k, i, t, v, q, a, c, r, role, rev, at}."""
    o = {"id": str(e.id), "k": e.kind, "at": ms(e.created_at)}
    for key, val in (("i", e.intent), ("t", e.text), ("v", e.up), ("q", e.question), ("a", e.answer), ("c", e.comment), ("r", e.ai_result)):
        if val is not None:
            o[key] = val
    if e.kind == "fb":
        o["role"] = e.role
        o.setdefault("c", "")
    if e.reviewed_at:
        o["rev"] = ms(e.reviewed_at)
    return o


@router.post("/api/events", status_code=status.HTTP_201_CREATED, summary="Add a question log entry, a rating, an AI result or an escalation")
def add_event(body: EventIn, db: Session = Depends(get_db), user: CurrentUser = Depends(current_user)) -> dict:
    if (body.kind == "q" and not body.intent) or (body.kind == "fb" and body.up is None) or (body.kind == "ai" and not body.result):
        raise HTTPException(422, "missing_field")
    e = Event(kind=body.kind, role=user.role, owner=user.sub)
    if body.kind == "q":
        e.intent, e.text = body.intent, scrub(body.text, 200)
    elif body.kind == "fb":
        e.up, e.question, e.answer, e.comment = body.up, scrub(body.question, 1000), scrub(body.answer, 2000), scrub(body.comment, 500) or ""
    elif body.kind == "ai":
        e.ai_result = body.result
    db.add(e)
    db.commit()
    return event_out(e)


@router.patch("/api/events/{eid}", summary="Change your own rating or add a comment")
def edit_event(eid: int, body: EventPatch, db: Session = Depends(get_db), user: CurrentUser = Depends(current_user)) -> dict:
    e = db.get(Event, eid)
    if e is None or e.kind != "fb" or e.owner != user.sub:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not_found")
    if body.up is not None and body.up != e.up:
        e.up, e.reviewed_at, e.created_at = body.up, None, utcnow()       # a new vote: back in the Review queue, counted now
    if body.comment is not None:
        e.comment = scrub(body.comment, 500) or ""
    db.commit()
    return event_out(e)


@router.get("/api/events", summary="Question log and ratings without names or IDs (staff)")
def list_events(db: Session = Depends(get_db), user: CurrentUser = Depends(require_roles("staff"))) -> list[dict]:
    rows = db.scalars(select(Event).order_by(Event.created_at.desc()).limit(MAX_LIST)).all()
    return [event_out(e) for e in reversed(rows)]


@router.post("/api/events/{eid}/review", summary="Mark a rating as reviewed (staff)")
def review_event(eid: int, db: Session = Depends(get_db), user: CurrentUser = Depends(require_roles("staff"))) -> dict:
    e = db.get(Event, eid)
    if e is None or e.kind != "fb":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not_found")
    e.reviewed_at = e.reviewed_at or utcnow()
    db.commit()
    return event_out(e)


@router.get("/api/analytics", summary="Aggregated Analytics (staff): counts only, never names or IDs")
def analytics(period: Literal["today", "7", "30", "all"] = Query("all"), db: Session = Depends(get_db),
              user: CurrentUser = Depends(require_roles("staff"))) -> dict:
    q = select(Event)
    if period != "all":
        now = datetime.now(timezone.utc)
        since = now.replace(hour=0, minute=0, second=0, microsecond=0) if period == "today" else now - timedelta(days=int(period))
        q = q.where(Event.created_at >= since)
    rows = db.scalars(q).all()
    questions = [e for e in rows if e.kind == "q"]
    by_intent: dict[str, int] = {}
    unanswered: dict[str, int] = {}
    for e in questions:
        by_intent[e.intent or "?"] = by_intent.get(e.intent or "?", 0) + 1
        if e.intent == "fb" and e.text:
            unanswered[e.text] = unanswered.get(e.text, 0) + 1
    ratings = [e for e in rows if e.kind == "fb"]
    return {
        "period": period,
        "questions": len(questions),
        "by_intent": dict(sorted(by_intent.items(), key=lambda kv: -kv[1])),
        "unanswered": [{"text": t, "count": n} for t, n in sorted(unanswered.items(), key=lambda kv: -kv[1])],
        "ratings": {"helpful": sum(1 for e in ratings if e.up), "not_helpful": sum(1 for e in ratings if e.up is False)},
        "review": {"open": sum(1 for e in ratings if e.up is False and e.question and not e.reviewed_at),
                   "done": sum(1 for e in ratings if e.up is False and e.question and e.reviewed_at)},
        "escalations": sum(1 for e in rows if e.kind == "esc"),
        "ai": {r: sum(1 for e in rows if e.kind == "ai" and e.ai_result == r) for r in ("answer", "unknown", "fallback")},
    }
