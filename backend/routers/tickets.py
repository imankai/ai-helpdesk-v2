"""Tickets.

GET   /api/tickets              staff: all tickets (optional filters ?prog=0402&year=3); student: only own
POST  /api/tickets              student: new ticket; the author (student_id) is taken from the token, never from the body
PATCH /api/tickets/{n}          staff only: status, priority, reply
POST  /api/tickets/{n}/rating   the author of a resolved ticket: 1-5 stars and a comment (once)
"""
import time

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from db import get_db
from models import Ticket, User
from programs import profile
from routers.chat import hub
from schemas import RatingIn, TicketIn, TicketOut, TicketPatch, ms
from security import CurrentUser, require_roles

router = APIRouter(prefix="/api/tickets", tags=["tickets"])


def ticket_out(t: Ticket) -> TicketOut:
    prog, year = profile(t.student_id)
    return TicketOut(n=t.id, uid=t.student_id, who=t.who, prog=prog, year=year, office=t.office, desc=t.description, status=t.status,
                     priority=t.priority or "medium", at=ms(t.created_at), replies=t.replies or [], steps=t.steps, rating=t.rating)


def now_ms() -> int:
    return int(time.time() * 1000)


@router.get("", response_model=list[TicketOut], summary="Tickets: all for staff, own for a student")
def list_tickets(prog: str | None = Query(None, pattern=r"^[0-9]{4}$", description="programme code, e.g. 0402"),
                 year: int | None = Query(None, ge=1, le=4, description="year of study"),
                 db: Session = Depends(get_db),
                 user: CurrentUser = Depends(require_roles("student", "staff"))) -> list[TicketOut]:
    q = select(Ticket).order_by(Ticket.created_at.desc())
    if user.role != "staff":
        q = q.where(Ticket.student_id == user.sub)
    rows = [ticket_out(t) for t in db.scalars(q)]
    # programme and year are not stored: they come from the student ID (programs.py), so the filter runs here
    return [t for t in rows if (prog is None or t.prog == prog) and (year is None or t.year == year)]


@router.post("", response_model=TicketOut, status_code=status.HTTP_201_CREATED, summary="New ticket (student)")
def create_ticket(body: TicketIn, tasks: BackgroundTasks, db: Session = Depends(get_db),
                  user: CurrentUser = Depends(require_roles("student"))) -> TicketOut:
    author = db.scalar(select(User).where(User.login == user.sub))
    if author is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid_token")
    t = Ticket(student_id=author.login, who=author.name, office=body.office, description=body.desc.strip(),
               status="Open", priority="medium", replies=[], steps=body.steps.model_dump() if body.steps else None)
    db.add(t)
    db.commit()
    db.refresh(t)
    out = ticket_out(t)
    tasks.add_task(hub.ticket, out)
    return out


@router.patch("/{n}", response_model=TicketOut, summary="Change status / priority or reply (staff)")
def update_ticket(n: int, body: TicketPatch, tasks: BackgroundTasks, db: Session = Depends(get_db),
                  user: CurrentUser = Depends(require_roles("staff"))) -> TicketOut:
    t = db.get(Ticket, n)
    if t is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not_found")
    if body.priority:
        t.priority = body.priority
    if body.reply and body.reply.strip():
        t.replies = list(t.replies or []) + [{"text": body.reply.strip(), "at": now_ms()}]   # a new list: JSON change is saved
        if t.status == "Open" and not body.status:
            t.status = "In progress"
    if body.status:
        t.status = body.status
    db.commit()
    db.refresh(t)
    out = ticket_out(t)
    tasks.add_task(hub.ticket, out)
    return out


@router.post("/{n}/rating", response_model=TicketOut, summary="Rate a resolved ticket (its author)")
def rate_ticket(n: int, body: RatingIn, tasks: BackgroundTasks, db: Session = Depends(get_db),
                user: CurrentUser = Depends(require_roles("student"))) -> TicketOut:
    t = db.get(Ticket, n)
    if t is None or t.student_id != user.sub:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not_found")
    if t.status != "Resolved" or t.rating:
        raise HTTPException(status.HTTP_409_CONFLICT, "cannot_rate")
    t.rating = {"stars": body.stars, "comment": body.comment.strip(), "at": now_ms()}
    db.commit()
    db.refresh(t)
    out = ticket_out(t)
    tasks.add_task(hub.ticket, out)
    return out
