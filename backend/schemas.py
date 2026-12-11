"""Pydantic schemas. Field names follow the front end (app.js): n, uid, who, office, desc, at (ms since epoch)…"""
import re
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

OFFICES = ("Registrar", "IT Support", "Finance", "Student Affairs")
Office = Literal["Registrar", "IT Support", "Finance", "Student Affairs"]
Status = Literal["Open", "In progress", "Resolved", "Closed"]
Priority = Literal["high", "medium", "low"]
Lang = Literal["en", "kk", "ru"]


def ms(dt: datetime | None) -> int:
    """datetime -> milliseconds since epoch (SQLite returns naive datetimes: they are UTC)."""
    if dt is None:
        return 0
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp() * 1000)


# ---------- auth ----------
STUDENT_ID_RE = re.compile(r"[0-9]{9}")          # year of admission (2) + programme (4) + number (3)


def valid_login(login: str) -> bool:
    """A student ID of exactly 9 digits, or "staff"."""
    return login == "staff" or STUDENT_ID_RE.fullmatch(login) is not None


class LoginIn(BaseModel):
    login: str = Field(min_length=1, max_length=64, examples=["240103028"],
                       description='Student ID (exactly 9 digits) or "staff"')
    password: str = Field(min_length=1, max_length=128, examples=["demo123"])

    @field_validator("login")
    @classmethod
    def _login_format(cls, v: str) -> str:
        v = v.strip().lower()
        if not valid_login(v):
            raise ValueError('a student ID has 9 digits; the staff login is "staff"')
        return v


class TokenOut(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    role: Literal["student", "staff", "guest"]
    login: str
    name: str


# ---------- tickets ----------
class Steps(BaseModel):
    t: str = Field(max_length=100)
    l: list[str] = Field(max_length=20)


class TicketIn(BaseModel):
    """student_id is never read from the body: it comes from the token. Unknown fields are ignored."""
    model_config = ConfigDict(extra="ignore")
    office: Office
    desc: str = Field(min_length=1, max_length=2000)
    steps: Steps | None = None


class TicketPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Status | None = None
    priority: Priority | None = None
    reply: str | None = Field(default=None, min_length=1, max_length=2000)


class RatingIn(BaseModel):
    stars: int = Field(ge=1, le=5)
    comment: str = Field(default="", max_length=500)


class Reply(BaseModel):
    text: str
    at: int


class Rating(BaseModel):
    stars: int
    comment: str = ""
    at: int


class TicketOut(BaseModel):
    n: int
    uid: str
    who: str
    prog: str | None = None     # programme code of the author (programs.js), from the student ID
    year: int | None = None     # year of study of the author, 1-4
    office: str
    desc: str
    status: str
    priority: str
    at: int
    replies: list[Reply]
    steps: Steps | None = None
    rating: Rating | None = None


# ---------- live chat ----------
class HistLine(BaseModel):
    me: bool
    t: str = Field(max_length=400)


class ChatStartIn(BaseModel):
    lang: Lang = "en"
    hist: list[HistLine] = Field(default_factory=list, max_length=16)


class MessageOut(BaseModel):
    id: int
    by: str            # s | t | j | x | xs
    t: str | None = None
    at: int


class SessionOut(BaseModel):
    id: int
    uid: str
    role: str
    who: str
    prog: str | None = None     # student's programme code and year of study (None for a visitor)
    year: int | None = None
    lang: str
    status: str
    staff: str | None = None
    at: int
    upd: int
    hist: list[HistLine]
    msgs: list[MessageOut]


# ---------- staff tools ----------
class ResetIn(BaseModel):
    """Protection against an accidental click: the reset runs only with {"confirm": "RESET"}."""
    model_config = ConfigDict(extra="ignore")
    confirm: str | None = Field(default=None, max_length=20, examples=["RESET"])


class ResetCounts(BaseModel):
    tickets: int
    chats: int
    conversations: int
    events: int


class ResetOut(BaseModel):
    deleted: ResetCounts        # created by hand (and, for conversations and events, every row: they are seeded again)
    restored: ResetCounts       # demo records back in their seed state
    marked: int                 # tickets of the first demo that got the demo marker instead of being deleted
