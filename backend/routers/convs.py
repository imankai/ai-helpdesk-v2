"""Conversation history (US23) and the user's own data (US28).

GET    /api/convs?q=...              own conversations (newest first), optionally only those with a message containing q
POST   /api/convs                    start a conversation {cid, msgs} (or add to it if it exists)
POST   /api/convs/{cid}/messages     continue a conversation {msgs}
DELETE /api/convs/{cid}              delete one conversation
GET    /api/me/summary               counts of what is stored about the user (conversations, messages, ratings, questions)
DELETE /api/me/history               "Delete history": the user's conversations and answer ratings are deleted and the user's
                                     ID is taken off the question log; tickets and other requests stay
Signed-in students and staff only: visitors have no history (403). Someone else's conversation is "not found" (404).
At most 30 conversations per user (the oldest goes) and 150 messages per conversation (the first ones go), as in the front end.
Message HTML is sanitized (sanitize.py): the browser shows it again with innerHTML.
"""
import re

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from db import get_db
from models import Conversation, ConversationMessage, Event, utcnow
from sanitize import clean_html, text_of
from schemas import ms
from security import CurrentUser, require_roles

router = APIRouter(tags=["conversations"])

CONV_MAX, CONV_MSGS = 30, 150
CID_RE = re.compile(r"^[\w.-]{1,64}$")
CLS_RE = re.compile(r"^[a-z][a-z ]{0,39}$")
signed_in = require_roles("student", "staff")


class MsgIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    c: str = Field(max_length=40, description='row class: "row me" (the user), "row" (Help Desk), "row staff", "sys"')
    h: str = Field(max_length=20000, description="bubble HTML (sanitized on the server)")


class ConvIn(BaseModel):
    cid: str = Field(max_length=64)
    msgs: list[MsgIn] = Field(default_factory=list, max_length=CONV_MSGS)


class MsgsIn(BaseModel):
    msgs: list[MsgIn] = Field(min_length=1, max_length=CONV_MSGS)


def conv_out(c: Conversation) -> dict:
    """The shape of st.convs[uid][…] in the front end: {id, at, upd, msgs: [{c, h, t, at}]}."""
    return {"id": c.cid, "at": ms(c.created_at), "upd": ms(c.updated_at),
            "msgs": [{"c": m.cls, "h": m.html, "t": m.text, "at": ms(m.created_at)} for m in c.messages]}


def _own(db: Session, user: CurrentUser, cid: str) -> Conversation | None:
    return db.scalar(select(Conversation).where(Conversation.owner == user.sub, Conversation.cid == cid)
                     .options(selectinload(Conversation.messages)))


def _append(db: Session, c: Conversation, msgs: list[MsgIn]) -> None:
    for m in msgs:
        if not CLS_RE.match(m.c):
            raise HTTPException(422, "bad_message")
        html = clean_html(m.h)
        c.messages.append(ConversationMessage(cls=m.c, html=html, text=text_of(html)[:4000]))
    extra = len(c.messages) - CONV_MSGS
    if extra > 0:
        for old in c.messages[:extra]:
            c.messages.remove(old)
    c.updated_at = utcnow()


@router.get("/api/convs", summary="Own conversations (search with q)")
def list_convs(q: str = Query("", max_length=200), db: Session = Depends(get_db), user: CurrentUser = Depends(signed_in)) -> list[dict]:
    rows = db.scalars(select(Conversation).where(Conversation.owner == user.sub).options(selectinload(Conversation.messages))
                      .order_by(Conversation.updated_at.desc())).all()
    needle = q.strip().lower()
    if needle:
        rows = [c for c in rows if any(needle in m.text.lower() for m in c.messages)]
    return [conv_out(c) for c in rows]


@router.post("/api/convs", status_code=status.HTTP_201_CREATED, summary="Start a conversation (or add to an existing one)")
def start_conv(body: ConvIn, db: Session = Depends(get_db), user: CurrentUser = Depends(signed_in)) -> dict:
    if not CID_RE.match(body.cid):
        raise HTTPException(422, "bad_id")
    for _ in range(3):
        c = find_own(db, user, body.cid)
        if c is None:
            count = db.scalar(select(func.count()).select_from(Conversation).where(Conversation.owner == user.sub))
            if count >= CONV_MAX:                   # the oldest conversation makes room, as in the front end
                oldest = db.scalar(select(Conversation).where(Conversation.owner == user.sub).order_by(Conversation.updated_at).limit(1))
                db.delete(oldest)
                db.flush()
            c = Conversation(cid=body.cid, owner=user.sub)
            db.add(c)
        _append(db, c, body.msgs)
        try:
            db.commit()
            return conv_out(_own(db, user, body.cid))
        except IntegrityError:
            # a parallel request created this conversation a moment earlier (unique owner + cid): add the rows to it instead
            db.rollback()
    raise HTTPException(status.HTTP_409_CONFLICT, "conflict")


def find_own(db: Session, user: CurrentUser, cid: str) -> Conversation | None:
    return _own(db, user, cid)


@router.post("/api/convs/{cid}/messages", summary="Continue an own conversation")
def add_messages(cid: str, body: MsgsIn, db: Session = Depends(get_db), user: CurrentUser = Depends(signed_in)) -> dict:
    c = _own(db, user, cid)
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not_found")
    _append(db, c, body.msgs)
    db.commit()
    return conv_out(_own(db, user, cid))


@router.delete("/api/convs/{cid}", summary="Delete an own conversation")
def delete_conv(cid: str, db: Session = Depends(get_db), user: CurrentUser = Depends(signed_in)) -> dict:
    c = _own(db, user, cid)
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not_found")
    db.delete(c)
    db.commit()
    return {"deleted": cid}


def _summary(db: Session, sub: str) -> dict:
    convs = db.scalar(select(func.count()).select_from(Conversation).where(Conversation.owner == sub))
    msgs = db.scalar(select(func.count()).select_from(ConversationMessage).join(Conversation).where(Conversation.owner == sub))
    ev = lambda kind: db.scalar(select(func.count()).select_from(Event).where(Event.owner == sub, Event.kind == kind))  # noqa: E731
    return {"convs": convs, "msgs": msgs, "ratings": ev("fb"), "questions": ev("q")}


@router.get("/api/me/summary", summary="What is stored about me on the server (counts)")
def my_summary(db: Session = Depends(get_db), user: CurrentUser = Depends(signed_in)) -> dict:
    return _summary(db, user.sub)


@router.delete("/api/me/history", summary="Delete history: own conversations and ratings; tickets stay (US28)")
def delete_history(db: Session = Depends(get_db), user: CurrentUser = Depends(signed_in)) -> dict:
    before = _summary(db, user.sub)
    for c in db.scalars(select(Conversation).where(Conversation.owner == user.sub)).all():
        db.delete(c)                                                    # messages go with it (cascade)
    db.execute(delete(Event).where(Event.owner == user.sub, Event.kind == "fb"))
    # the question log keeps the counts for Analytics, without the user's ID
    db.execute(update(Event).where(Event.owner == user.sub).values(owner=None))
    db.commit()
    return {"convs": before["convs"], "ratings": before["ratings"]}
