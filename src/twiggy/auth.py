import hashlib
import re
import secrets
from collections import defaultdict, deque
from threading import Lock
from time import monotonic

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from twiggy.db import get_db
from twiggy.models import AccessToken, User

_PASSWORD_HASHER = PasswordHasher()
_TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{43}$")


def hash_password(password: str) -> str:
    return _PASSWORD_HASHER.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _PASSWORD_HASHER.verify(password_hash, password)
    except VerifyMismatchError:
        return False


def hash_access_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_access_token() -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    return token, hash_access_token(token)


def resolve_bearer_token(db: Session, authorization: str | None) -> User | None:
    if authorization is None:
        return None

    parts = authorization.split()
    if (
        len(parts) != 2
        or parts[0].lower() != "bearer"
        or not _TOKEN_PATTERN.fullmatch(parts[1])
    ):
        return None

    token_hash = hash_access_token(parts[1])
    return db.scalar(
        select(User)
        .join(AccessToken, AccessToken.user_id == User.id)
        .where(AccessToken.token_hash == token_hash)
    )


class LoginRateLimiter:
    def __init__(
        self,
        max_attempts: int = 10,
        window_seconds: float = 60,
        detail_message: str = "Too many login attempts",
    ) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self.detail_message = detail_message
        self._attempts: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check_and_record(self, client_ip: str) -> None:
        now = monotonic()
        with self._lock:
            attempts = self._attempts[client_ip]
            cutoff = now - self.window_seconds
            while attempts and attempts[0] <= cutoff:
                attempts.popleft()
            if len(attempts) >= self.max_attempts:
                retry_after = max(1, int(self.window_seconds - (now - attempts[0])))
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=self.detail_message,
                    headers={"Retry-After": str(retry_after)},
                )
            attempts.append(now)

    def clear(self) -> None:
        with self._lock:
            self._attempts.clear()


login_rate_limiter = LoginRateLimiter()


def get_current_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User:
    unauthorized = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or missing bearer token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    user = resolve_bearer_token(db, authorization)
    if user is None:
        raise unauthorized
    return user


def get_client_ip(request: Request) -> str:
    if request.client is None:
        return "unknown"
    return request.client.host