"""Passwords (bcrypt), JWT (HS256) and the login rate limit."""
import logging
import os
import re
import secrets
import threading
import time
from collections import deque
from dataclasses import dataclass

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

log = logging.getLogger("helpdesk.security")

JWT_ALG = "HS256"
STUDENT_SUB_RE = re.compile(r"[0-9]{9}")
TOKEN_TTL = 12 * 3600               # seconds
GUEST_TTL = 12 * 3600

_secret = os.environ.get("JWT_SECRET")
if not _secret:
    # without a secret the server still works, but tokens stop working after every restart
    log.warning("JWT_SECRET is not set: using a random secret for this process")
    _secret = secrets.token_urlsafe(48)
JWT_SECRET: str = _secret

BCRYPT_ROUNDS = int(os.environ.get("BCRYPT_ROUNDS", "12"))

DEFAULT_ORIGINS = (
    "https://ai-helpdesk-v2.netlify.app",
    "http://localhost:8000", "http://127.0.0.1:8000",      # python -m http.server
    "http://localhost:5500", "http://127.0.0.1:5500",      # VS Code Live Server
    "http://localhost:8888",                               # netlify dev
)


def allowed_origins() -> list[str]:
    """ALLOWED_ORIGINS: comma-separated exact origins (scheme://host[:port], no trailing slash). Used by CORS and the WebSocket."""
    raw = os.environ.get("ALLOWED_ORIGINS", "")
    items = [o.strip().rstrip("/") for o in raw.split(",") if o.strip()]
    return items or list(DEFAULT_ORIGINS)


# ---------- passwords ----------
def _pw(password: str) -> bytes:
    return password.encode("utf-8")[:72]          # bcrypt uses at most 72 bytes


def hash_password(password: str) -> str:
    return bcrypt.hashpw(_pw(password), bcrypt.gensalt(rounds=BCRYPT_ROUNDS)).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(_pw(password), password_hash.encode("ascii"))
    except ValueError:
        return False


# ---------- tokens ----------
@dataclass(frozen=True)
class CurrentUser:
    sub: str       # student ID (9 digits), "staff" or guest-xxxxxxxx
    role: str      # student | staff | guest
    name: str


def create_token(sub: str, role: str, name: str, ttl: int = TOKEN_TTL) -> str:
    now = int(time.time())
    return jwt.encode({"sub": sub, "role": role, "name": name, "iat": now, "exp": now + ttl}, JWT_SECRET, algorithm=JWT_ALG)


def decode_token(token: str) -> CurrentUser:
    """Raises HTTPException 401 for a forged, expired or malformed token."""
    try:
        p = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALG], options={"require": ["sub", "role", "exp"]})
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid_token", headers={"WWW-Authenticate": "Bearer"})
    if p.get("role") not in ("student", "staff", "guest") or not isinstance(p.get("sub"), str):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid_token", headers={"WWW-Authenticate": "Bearer"})
    # a student token must name a 9-digit student ID: tokens issued for the old 8-digit demo IDs stop working after the migration
    if p["role"] == "student" and not STUDENT_SUB_RE.fullmatch(p["sub"]):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid_token", headers={"WWW-Authenticate": "Bearer"})
    return CurrentUser(sub=p["sub"], role=p["role"], name=str(p.get("name") or ""))


bearer = HTTPBearer(auto_error=False, description="JWT from POST /api/auth/login or /api/auth/guest")


def current_user(cred: HTTPAuthorizationCredentials | None = Depends(bearer)) -> CurrentUser:
    if cred is None or cred.scheme.lower() != "bearer":
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "not_authenticated", headers={"WWW-Authenticate": "Bearer"})
    return decode_token(cred.credentials)


def require_roles(*roles: str):
    def dep(user: CurrentUser = Depends(current_user)) -> CurrentUser:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "forbidden")
        return user
    return dep


# ---------- brute-force protection: 10 failed logins from one IP in 10 minutes -> 429 ----------
class LoginLimiter:
    def __init__(self, max_failures: int = 10, window: float = 600.0):
        self.max_failures, self.window = max_failures, window
        self._fails: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, ip: str, now: float) -> deque[float]:
        q = self._fails.get(ip)
        if q is None:
            return deque()
        while q and now - q[0] > self.window:
            q.popleft()
        if not q:
            del self._fails[ip]
        return q

    def blocked(self, ip: str) -> int:
        """0 if the IP may try, else seconds until it may try again."""
        now = time.monotonic()
        with self._lock:
            q = self._prune(ip, now)
            if len(q) >= self.max_failures:
                return max(1, int(self.window - (now - q[0])) + 1)
            return 0

    def fail(self, ip: str) -> None:
        now = time.monotonic()
        with self._lock:
            if len(self._fails) > 10000:                  # memory bound: drop IPs with only old failures
                for k in list(self._fails):
                    self._prune(k, now)
            self._fails.setdefault(ip, deque()).append(now)

    def reset(self) -> None:
        with self._lock:
            self._fails.clear()


login_limiter = LoginLimiter()
