"""POST /api/auth/login and POST /api/auth/guest."""
import secrets

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from db import get_db
from models import User
from schemas import LoginIn, TokenOut
from security import GUEST_TTL, TOKEN_TTL, create_token, hash_password, login_limiter, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])

# compared against when the login does not exist, so a wrong ID takes as long as a wrong password
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def client_ip(request: Request) -> str:
    """The address the login limit counts. Render's proxy appends the visitor's address to X-Forwarded-For, so only the LAST
    entry is trusted: earlier entries come from the client and can be forged. Without the header (local run): the socket address."""
    xff = request.headers.get("x-forwarded-for", "")
    last = xff.split(",")[-1].strip() if xff else ""
    if last:
        return last
    return request.client.host if request.client else "unknown"


@router.post("/login", response_model=TokenOut, summary="Sign in with a student ID or 'staff'",
             responses={401: {"description": "Wrong ID or password"}, 429: {"description": "Too many failed attempts"}})
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)) -> TokenOut:
    ip = client_ip(request)
    wait = login_limiter.blocked(ip)
    if wait:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too_many_attempts", headers={"Retry-After": str(wait)})
    user = db.scalar(select(User).where(User.login == body.login.strip().lower()))
    ok = verify_password(body.password, user.password_hash if user else _DUMMY_HASH)
    if not user or not ok:
        login_limiter.fail(ip)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid_credentials")
    return TokenOut(access_token=create_token(user.login, user.role, user.name), expires_in=TOKEN_TTL,
                    role=user.role, login=user.login, name=user.name)


@router.post("/guest", response_model=TokenOut, summary="Token for a visitor without an account (role guest)")
def guest() -> TokenOut:
    sub = "guest-" + secrets.token_hex(4)
    return TokenOut(access_token=create_token(sub, "guest", "Visitor", GUEST_TTL), expires_in=GUEST_TTL,
                    role="guest", login=sub, name="Visitor")
