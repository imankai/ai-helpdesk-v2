"""SQLAlchemy models. The same fields as the front end (app.js) keeps in localStorage.

Works with PostgreSQL and SQLite: JSON columns use the generic JSON type, times are stored in UTC.
"""
from datetime import datetime, timezone

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    login: Mapped[str] = mapped_column(String(64), unique=True, index=True)   # student ID (9 digits) or "staff"
    password_hash: Mapped[str] = mapped_column(String(100))                  # bcrypt, never the password
    role: Mapped[str] = mapped_column(String(16))                            # student | staff
    name: Mapped[str] = mapped_column(String(100))


class Ticket(Base):
    """A Help Desk ticket. id is the ticket number shown to users (#10226)."""
    __tablename__ = "tickets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    student_id: Mapped[str] = mapped_column(String(64), index=True)          # users.login of the author
    who: Mapped[str] = mapped_column(String(100))                            # author's name at creation time
    office: Mapped[str] = mapped_column(String(40))
    description: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="Open")          # Open | In progress | Resolved | Closed
    priority: Mapped[str] = mapped_column(String(10), default="medium")      # high | medium | low
    steps: Mapped[dict | None] = mapped_column(JSON, nullable=True)          # self-help steps tried: {t, l: [..]}
    replies: Mapped[list] = mapped_column(JSON, default=list)                # [{text, at}] at = ms since epoch
    rating: Mapped[dict | None] = mapped_column(JSON, nullable=True)         # {stars, comment, at}
    # demo record added by seed.py (seed_key names it, so a second run does not add it again); False = created by a user
    is_seed: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    seed_key: Mapped[str | None] = mapped_column(String(40), nullable=True, unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class ChatSession(Base):
    """A live chat between a student (or a visitor) and staff."""
    __tablename__ = "chat_sessions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    owner: Mapped[str] = mapped_column(String(64), index=True)               # token sub: student ID or guest-xxxxxxxx
    owner_role: Mapped[str] = mapped_column(String(16))                      # student | guest
    who: Mapped[str] = mapped_column(String(100))
    lang: Mapped[str] = mapped_column(String(2), default="en")               # en | kk | ru
    status: Mapped[str] = mapped_column(String(10), default="wait")          # wait | active | closed
    staff_name: Mapped[str | None] = mapped_column(String(100), nullable=True)
    hist: Mapped[list] = mapped_column(JSON, default=list)                   # the bot conversation before the handover
    is_seed: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())   # demo chat added by seed.py
    seed_key: Mapped[str | None] = mapped_column(String(40), nullable=True, unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    messages: Mapped[list["ChatMessage"]] = relationship(
        back_populates="session", order_by="ChatMessage.id", cascade="all, delete-orphan")


class ChatMessage(Base):
    """kind: s = student/visitor, t = staff, j = staff joined, x = closed by staff, xs = closed by the student."""
    __tablename__ = "chat_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("chat_sessions.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(2))
    author: Mapped[str] = mapped_column(String(64))
    text: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    session: Mapped[ChatSession] = relationship(back_populates="messages")


# ---------- knowledge base (US16): entries with versions and a log of status changes ----------
class KbEntry(Base):
    """A knowledge base entry: FAQ, office, event, club, teacher or campus place. The active content is version vn."""
    __tablename__ = "kb_entries"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)            # "reg", "t-kairatova", "kb1796…"
    kind: Mapped[str] = mapped_column(String(16))                            # faq | office | event | club | teacher | place
    intent: Mapped[str | None] = mapped_column(String(32), nullable=True)    # built-in chat intent linked to the entry
    status: Mapped[str] = mapped_column(String(16), default="published")     # published | archived
    vn: Mapped[int] = mapped_column(Integer, default=1)                      # number of the active version
    position: Mapped[int] = mapped_column(Integer, default=0)                # order of the entries (seed order, then new ones)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    versions: Mapped[list["KbVersion"]] = relationship(
        back_populates="entry", order_by="KbVersion.n", cascade="all, delete-orphan")
    log: Mapped[list["KbLog"]] = relationship(
        back_populates="entry", order_by="KbLog.id", cascade="all, delete-orphan")


class KbVersion(Base):
    """One saved content of an entry. Every create or edit adds a version with its author and date."""
    __tablename__ = "kb_versions"
    __table_args__ = (UniqueConstraint("entry_id", "n"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entry_id: Mapped[str] = mapped_column(ForeignKey("kb_entries.id", ondelete="CASCADE"), index=True)
    n: Mapped[int] = mapped_column(Integer)
    act: Mapped[str] = mapped_column(String(16))                             # create | edit
    author: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    cat: Mapped[str] = mapped_column(String(16))
    src: Mapped[str] = mapped_column(String(16))
    q: Mapped[dict] = mapped_column(JSON)                                    # {"en": [title, other wordings…], "kk": […], "ru": […]}
    a: Mapped[dict] = mapped_column(JSON)                                    # {"en": answer, "kk": …, "ru": …}
    x: Mapped[dict | None] = mapped_column(JSON, nullable=True)              # event / club / teacher fields

    entry: Mapped[KbEntry] = relationship(back_populates="versions")


class KbLog(Base):
    """A status change of an entry: archive, restore or rollback (from version -> to version), with author and date."""
    __tablename__ = "kb_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entry_id: Mapped[str] = mapped_column(ForeignKey("kb_entries.id", ondelete="CASCADE"), index=True)
    act: Mapped[str] = mapped_column(String(16))                             # archive | restore | rollback
    author: Mapped[str] = mapped_column(String(100))
    from_n: Mapped[int | None] = mapped_column(Integer, nullable=True)
    to_n: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    entry: Mapped[KbEntry] = relationship(back_populates="log")


# ---------- event log and feedback (Analytics, Review queue) ----------
class Event(Base):
    """One entry of the question log or feedback. kind: q = a question and the topic it was routed to, fb = a Helpful /
    Not helpful rating (with the question, the answer and a comment), ai = the result of an AI call, esc = "Talk to staff".
    owner (the token's sub) is used only for "my own rating" and Delete history; it is never returned by the API."""
    __tablename__ = "events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(8), index=True)                 # q | fb | ai | esc
    intent: Mapped[str | None] = mapped_column(String(64), nullable=True)    # q: the topic / knowledge base entry ("fb" = not understood)
    text: Mapped[str | None] = mapped_column(Text, nullable=True)            # q: the question, only when it was not understood
    up: Mapped[bool | None] = mapped_column(Boolean, nullable=True)          # fb: True = Helpful
    question: Mapped[str | None] = mapped_column(Text, nullable=True)        # fb
    answer: Mapped[str | None] = mapped_column(Text, nullable=True)          # fb
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)         # fb
    ai_result: Mapped[str | None] = mapped_column(String(16), nullable=True) # ai: answer | unknown | fallback
    role: Mapped[str | None] = mapped_column(String(16), nullable=True)      # student | staff | guest
    owner: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


# ---------- conversation history (US23): the user's own chat conversations ----------
class Conversation(Base):
    """One chat conversation of a signed-in student or staff member (visitors have none). cid is the id the front end gave it."""
    __tablename__ = "conversations"
    __table_args__ = (UniqueConstraint("owner", "cid"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    cid: Mapped[str] = mapped_column(String(64))
    owner: Mapped[str] = mapped_column(String(64), index=True)               # users.login
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    messages: Mapped[list["ConversationMessage"]] = relationship(
        back_populates="conversation", order_by="ConversationMessage.id", cascade="all, delete-orphan")


class ConversationMessage(Base):
    """One row of a conversation as the chat shows it: cls is the row's class ("row me" = the user), html the sanitized
    bubble markup, text its plain text for search."""
    __tablename__ = "conversation_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    cls: Mapped[str] = mapped_column(String(40))
    html: Mapped[str] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    conversation: Mapped[Conversation] = relationship(back_populates="messages")
