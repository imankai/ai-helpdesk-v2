"""Live chat between a student (or a visitor) and staff.

REST
  POST /api/chat/sessions                 student / visitor: join the staff queue (or continue the open session)
  GET  /api/chat/sessions                 staff: open sessions and the last 30 closed ones; student / visitor: own sessions
  GET  /api/chat/sessions/{id}/messages   history of one session (its owner or staff)

WebSocket  /ws/chat?token=<JWT>
  client -> server  {"type": "message", "session_id": 1, "text": "..."}
                    {"type": "join",  "session_id": 1}        staff only
                    {"type": "close", "session_id": 1}        staff or the owner
                    {"type": "ping"}
  server -> client  {"type": "session", "session": {...}, "message": {...} | null}
                    {"type": "ticket",  "ticket": {...}}      ticket created or changed (staff and the ticket's author)
                    {"type": "error",   "error": "forbidden" | "not_found" | "bad_request"}
                    {"type": "pong"}
Staff connections receive every session; a student or visitor receives only their own. Messages are stored in chat_messages.
The hub lives in memory: the service runs as one process (one Render instance).
"""
import asyncio
import json
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, WebSocket, WebSocketDisconnect, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from db import SessionLocal, get_db
from models import ChatMessage, ChatSession, utcnow
from programs import profile
from schemas import ChatStartIn, MessageOut, SessionOut, ms
from security import CurrentUser, allowed_origins, current_user, decode_token, require_roles

log = logging.getLogger("helpdesk.chat")
router = APIRouter(tags=["chat"])

MAX_TEXT = {"s": 1000, "t": 2000}
MAX_MSGS = 300          # messages returned per session
CLOSED_SHOWN = 30       # closed sessions in the staff list (the most recent ones)


# ---------- serialisation ----------
def message_out(m: ChatMessage) -> MessageOut:
    return MessageOut(id=m.id, by=m.kind, t=m.text, at=ms(m.created_at))


def session_out(s: ChatSession) -> SessionOut:
    prog, year = profile(s.owner) if s.owner_role == "student" else (None, None)
    return SessionOut(id=s.id, uid=s.owner, role=s.owner_role, who=s.who, prog=prog, year=year, lang=s.lang, status=s.status, staff=s.staff_name,
                      at=ms(s.created_at), upd=ms(s.updated_at), hist=s.hist or [],
                      msgs=[message_out(m) for m in s.messages[-MAX_MSGS:]])


def can_see(user: CurrentUser, s: ChatSession) -> bool:
    return user.role == "staff" or s.owner == user.sub


# ---------- the hub: who is connected ----------
class Hub:
    """Open WebSocket connections. Each connection remembers its event loop: a send is run on that loop
    (uvicorn has one loop; the test client gives every connection its own)."""

    def __init__(self) -> None:
        self.conns: dict[WebSocket, tuple[CurrentUser, asyncio.AbstractEventLoop]] = {}

    def add(self, ws: WebSocket, user: CurrentUser) -> None:
        self.conns[ws] = (user, asyncio.get_running_loop())

    def remove(self, ws: WebSocket) -> None:
        self.conns.pop(ws, None)

    @staticmethod
    async def _send_one(ws: WebSocket, loop: asyncio.AbstractEventLoop, data: str) -> None:
        if loop is asyncio.get_running_loop():
            await ws.send_text(data)
        else:
            await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(ws.send_text(data), loop))

    async def _send(self, owner: str, payload: dict) -> None:
        data = json.dumps(payload, ensure_ascii=False)
        targets = [(ws, loop) for ws, (u, loop) in list(self.conns.items()) if u.role == "staff" or u.sub == owner]
        results = await asyncio.gather(*(self._send_one(ws, loop, data) for ws, loop in targets), return_exceptions=True)
        for (ws, _), r in zip(targets, results):
            if isinstance(r, Exception):
                self.remove(ws)

    async def session(self, s: SessionOut, message: MessageOut | None = None) -> None:
        await self._send(s.uid, {"type": "session", "session": s.model_dump(),
                                 "message": message.model_dump() if message else None})

    async def ticket(self, t) -> None:
        await self._send(t.uid, {"type": "ticket", "ticket": t.model_dump()})


hub = Hub()


# ---------- operations shared by REST and the WebSocket ----------
def _load(db: Session, sid: int) -> ChatSession | None:
    return db.scalar(select(ChatSession).where(ChatSession.id == sid).options(selectinload(ChatSession.messages)))


def _add(db: Session, s: ChatSession, kind: str, author: str, text: str | None = None) -> ChatMessage:
    m = ChatMessage(session_id=s.id, kind=kind, author=author, text=text)
    db.add(m)
    s.updated_at = utcnow()
    db.commit()
    db.refresh(s)
    return m


def chat_action(user: CurrentUser, action: str, sid, text=None) -> tuple[SessionOut, MessageOut | None] | str:
    """Runs one WebSocket action; returns (session, new message) or an error code."""
    if not isinstance(sid, int) or isinstance(sid, bool):
        return "bad_request"
    with SessionLocal() as db:
        s = _load(db, sid)
        if s is None or not can_see(user, s):
            return "not_found"
        if action == "message":
            kind = "t" if user.role == "staff" else "s"
            body = text.strip()[:MAX_TEXT[kind]] if isinstance(text, str) else ""
            if not body:
                return "bad_request"
            if s.status == "closed":
                return "closed"
            if kind == "t" and s.status == "wait":            # replying joins a waiting chat first
                s.status, s.staff_name = "active", user.name
                _add(db, s, "j", user.sub)
            m = _add(db, s, kind, user.sub, body)
        elif action == "join":
            if user.role != "staff":
                return "forbidden"
            if s.status != "wait":
                return "bad_request"
            s.status, s.staff_name = "active", user.name
            m = _add(db, s, "j", user.sub)
        elif action == "close":
            if s.status == "closed":
                return "bad_request"
            s.status = "closed"
            m = _add(db, s, "x" if user.role == "staff" else "xs", user.sub)
        else:
            return "bad_request"
        s = _load(db, sid)
        return session_out(s), message_out(m)


# ---------- REST ----------
@router.post("/api/chat/sessions", response_model=SessionOut, summary="Join the staff queue (student or visitor)")
def start_session(body: ChatStartIn, tasks: BackgroundTasks, db: Session = Depends(get_db),
                  user: CurrentUser = Depends(require_roles("student", "guest"))) -> SessionOut:
    s = db.scalar(select(ChatSession).where(ChatSession.owner == user.sub, ChatSession.status != "closed")
                  .order_by(ChatSession.id.desc()))
    if s:
        s.lang = body.lang
        s.updated_at = utcnow()
    else:
        s = ChatSession(owner=user.sub, owner_role=user.role, who=user.name or "Visitor", lang=body.lang, status="wait",
                        hist=[h.model_dump() for h in body.hist])
        db.add(s)
    db.commit()
    out = session_out(_load(db, s.id))
    tasks.add_task(hub.session, out)
    return out


@router.get("/api/chat/sessions", response_model=list[SessionOut], summary="Sessions: all for staff, own for others")
def list_sessions(db: Session = Depends(get_db), user: CurrentUser = Depends(current_user)) -> list[SessionOut]:
    q = select(ChatSession).options(selectinload(ChatSession.messages))
    if user.role == "staff":
        open_ = db.scalars(q.where(ChatSession.status != "closed").order_by(ChatSession.created_at)).all()
        closed = db.scalars(q.where(ChatSession.status == "closed").order_by(ChatSession.updated_at.desc()).limit(CLOSED_SHOWN)).all()
        rows = list(open_) + list(closed)
    else:
        rows = db.scalars(q.where(ChatSession.owner == user.sub).order_by(ChatSession.id.desc()).limit(5)).all()
    return [session_out(s) for s in rows]


@router.get("/api/chat/sessions/{sid}/messages", response_model=list[MessageOut], summary="History of one session")
def session_messages(sid: int, db: Session = Depends(get_db), user: CurrentUser = Depends(current_user)) -> list[MessageOut]:
    s = _load(db, sid)
    if s is None or not can_see(user, s):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not_found")
    return [message_out(m) for m in s.messages]


# ---------- WebSocket ----------
def origin_allowed(origin: str | None) -> bool:
    """Browsers always send Origin on a WebSocket handshake: only the site's own origins may connect
    (CORS does not apply to WebSockets). Clients without Origin (tests, curl) authenticate with the token alone."""
    return origin is None or origin in allowed_origins()


@router.websocket("/ws/chat")
async def ws_chat(ws: WebSocket, token: str = "") -> None:
    if not origin_allowed(ws.headers.get("origin")):
        await ws.close(code=1008)
        return
    try:
        user = decode_token(token)
    except HTTPException:
        await ws.close(code=4401)
        return
    await ws.accept()
    hub.add(ws, user)
    try:
        while True:
            raw = await ws.receive_text()
            if len(raw) > 8192:
                await ws.send_json({"type": "error", "error": "too_large"})
                continue
            try:
                msg = json.loads(raw)
            except ValueError:
                msg = None
            if not isinstance(msg, dict):
                await ws.send_json({"type": "error", "error": "bad_request"})
                continue
            kind = msg.get("type")
            if kind == "ping":
                await ws.send_json({"type": "pong"})
                continue
            try:
                r = await run_in_threadpool(chat_action, user, kind, msg.get("session_id"), msg.get("text"))
            except Exception:                         # noqa: BLE001 - database trouble: tell the client, keep the socket
                log.exception("chat action failed")
                r = "unavailable"
            if isinstance(r, str):
                await ws.send_json({"type": "error", "error": r, "session_id": msg.get("session_id")})
            else:
                await hub.session(*r)
    except WebSocketDisconnect:
        pass
    finally:
        hub.remove(ws)
