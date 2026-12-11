"""Demo reset (POST /api/admin/reset-demo): a clean database before a demonstration.

    tickets         every ticket that is not a demo record (is_seed) is deleted; the demo tickets get back their seed status,
                    replies, rating and times (counted back from now) and keep their numbers. The eight tickets of the first
                    demo (10224-10231) were created before is_seed existed: a row with that number, the same author and the same
                    text is marked as a demo record and restored instead of deleted.
    live chats      all sessions and messages are deleted and the demo chats are created again.
    conversations   conversation history and the question log / ratings have no demo marker: every row comes either from
    events          seed_data/*.json or from someone using the site, so the tables are emptied and seeded again from seed_data.
    users, knowledge base   not touched (passwords stay as they are).

Everything runs in the caller's session: the router commits once at the end, so a failure changes nothing.
"""
from datetime import datetime, timezone

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from models import ChatMessage, ChatSession, Conversation, ConversationMessage, Event, Ticket
from seed import demo_chats, demo_tickets, first_tickets, seed_convs, seed_events

# fields a demo ticket gets back from the seed
_TICKET_FIELDS = ("student_id", "who", "office", "description", "status", "priority", "replies", "rating", "steps",
                  "created_at", "updated_at")


def _count(db: Session, model, *where) -> int:
    return db.scalar(select(func.count()).select_from(model).where(*where)) or 0


def reset_demo(db: Session) -> dict:
    now = datetime.now(timezone.utc)
    first = first_tickets(now)
    seeds = {t.seed_key: t for t in first + demo_tickets(now)}

    # 1. the first demo's tickets without a marker: the same ticket as in the seed -> mark it, so it is restored below
    marked = 0
    for s in first:
        row = db.get(Ticket, s.id)
        if row is not None and not row.is_seed and row.student_id == s.student_id and row.description == s.description:
            row.is_seed, row.seed_key = True, s.seed_key
            marked += 1
    db.flush()

    # 2. delete what is not a demo record (and a demo record the seed no longer has)
    gone = Ticket.is_seed.is_(False) | Ticket.seed_key.is_(None) | Ticket.seed_key.not_in(list(seeds))
    deleted_tickets = _count(db, Ticket, gone)
    db.execute(delete(Ticket).where(gone))
    deleted_chats = _count(db, ChatSession, ChatSession.is_seed.is_(False))
    db.execute(delete(ChatMessage))
    db.execute(delete(ChatSession))
    deleted_convs = _count(db, Conversation)
    db.execute(delete(ConversationMessage))
    db.execute(delete(Conversation))
    deleted_events = _count(db, Event)
    db.execute(delete(Event))
    db.flush()

    # 3. restore the demo tickets in place (same number), add the ones that are missing
    have = {t.seed_key: t for t in db.scalars(select(Ticket).where(Ticket.seed_key.is_not(None)))}
    for key, s in seeds.items():
        row = have.get(key)
        if row is None:
            db.add(s)                       # the first demo's tickets keep their fixed number, the others get the next one
        else:
            for f in _TICKET_FIELDS:
                setattr(row, f, getattr(s, f))
    db.flush()
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SELECT setval(pg_get_serial_sequence('tickets', 'id'), (SELECT MAX(id) FROM tickets))"))

    chats = demo_chats(now)
    db.add_all(chats)
    restored_convs = seed_convs(db)
    restored_events = seed_events(db)
    db.flush()
    return {
        "deleted": {"tickets": deleted_tickets, "chats": deleted_chats, "conversations": deleted_convs, "events": deleted_events},
        "restored": {"tickets": len(seeds), "chats": len(chats), "conversations": restored_convs, "events": restored_events},
        "marked": marked,
    }
