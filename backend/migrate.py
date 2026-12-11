"""Start-up migration: the old 8-digit demo IDs become 9-digit student IDs.

The database may still hold the users of the first demo (the old IDs of ID_MAP) and everything they own. migrate_student_ids()
renames them and moves what they own to the new ID:

    users.login                 the account itself (password, role and name are kept)
    tickets.student_id          tickets
    chat_sessions.owner         live chats
    chat_messages.author        the student's own messages in a live chat
    conversations.owner         conversation history (the demo conversation "d-<old>-add" becomes "d-<new>-add")
    events.owner                "my own rating" of answers

It is idempotent: once nothing carries an old ID, it changes nothing. Nothing is deleted. If the new ID already exists, the
old account is not renamed (no duplicate login) and is left as it is; it can no longer sign in anyway, because a student login
must have 9 digits. A token issued for an old ID gets 401 for the same reason (security.decode_token).
"""
import logging

from sqlalchemy import inspect, select, text, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, OperationalError, ProgrammingError
from sqlalchemy.orm import Session

from db import SessionLocal
from db import engine as default_engine
from models import ChatMessage, ChatSession, Conversation, Event, Ticket, User

log = logging.getLogger("helpdesk.migrate")

# old demo ID -> new student ID
ID_MAP = {
    "24010301": "250103176",    # Kamshat
    "24010302": "240103028",    # Imangali
    "24010303": "240103004",    # Kenan
    "24010304": "240103009",    # Zhanibek
    "24010305": "250107901",    # Dana
    "24010306": "230107902",    # Timur
}

# (model, column holding the login); updated_at is written back unchanged, so a renamed ID does not look like a new activity
_OWNED = (
    (Ticket, Ticket.student_id),
    (ChatSession, ChatSession.owner),
    (ChatMessage, ChatMessage.author),
    (Event, Event.owner),
)


def _move(db: Session, old: str, new: str) -> int:
    """Renames one old ID in every table. Returns the number of rows changed."""
    n = 0
    old_user = db.scalar(select(User).where(User.login == old))
    if old_user is not None:
        if db.scalar(select(User.id).where(User.login == new)) is None:
            old_user.login = new
            n += 1
        else:
            log.warning("user %s already exists: the old account %s is left as it is", new, old)
    for model, col in _OWNED:
        values = {col.key: new}
        if hasattr(model, "updated_at"):
            values["updated_at"] = model.updated_at
        n += db.execute(update(model).where(col == old).values(values).execution_options(synchronize_session=False)).rowcount or 0
    taken = set(db.scalars(select(Conversation.cid).where(Conversation.owner == new)))
    for c in db.scalars(select(Conversation).where(Conversation.owner == old)).all():
        cid = f"d-{new}-add" if c.cid == f"d-{old}-add" else c.cid
        if cid in taken:                     # the new owner already has a conversation with this id: keep both, do not merge
            log.warning("conversation %s of %s is already there: the old one is left as it is", cid, new)
            continue
        c.owner, c.cid = new, cid
        taken.add(cid)
        n += 1
    return n


def migrate_student_ids(session_factory=SessionLocal) -> int:
    """Runs the whole rename in one transaction. Safe to run on every start and from two processes at once: if another process
    committed the same rename a moment earlier, the conflicting insert is rolled back and the migration is simply done."""
    with session_factory() as db:
        try:
            n = sum(_move(db, old, new) for old, new in ID_MAP.items())
            db.commit()
        except IntegrityError:
            db.rollback()
            log.info("student IDs: migrated by another process, skipped")
            return 0
    if n:
        log.info("student IDs: %d rows moved from the old 8-digit IDs", n)
    return n


# ---------- demo-record markers: columns added after the tables were first created ----------
SEED_COLUMNS = ("tickets", "chat_sessions")


def add_seed_columns(eng: Engine = default_engine) -> list[str]:
    """create_all does not add new columns to a table that already exists (the production database), so is_seed and seed_key
    of tickets and chat_sessions are added here when missing. Existing rows get is_seed = false and no seed_key: they are
    kept as they are. Idempotent: a column that is already there is skipped."""
    added = []
    for table in SEED_COLUMNS:
        have = {c["name"] for c in inspect(eng).get_columns(table)}
        for col, ddl in (("is_seed", "BOOLEAN NOT NULL DEFAULT FALSE"), ("seed_key", "VARCHAR(40)")):
            if col in have:
                continue
            try:
                with eng.begin() as conn:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}"))
                added.append(f"{table}.{col}")
            except (OperationalError, ProgrammingError):          # added by another process a moment earlier
                log.info("%s.%s: already added", table, col)
        with eng.begin() as conn:
            conn.execute(text(f"CREATE UNIQUE INDEX IF NOT EXISTS ix_{table}_seed_key ON {table} (seed_key)"))
    if added:
        log.info("columns added: %s", ", ".join(added))
    return added
