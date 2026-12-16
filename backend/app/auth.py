import os
from datetime import datetime, timedelta
from typing import Optional

import bcrypt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from . import models
from .database import get_db

_DEV_SECRET = "dev-only-secret-change-me"
SECRET_KEY = os.environ.get("LEAGUE_APP_SECRET_KEY", _DEV_SECRET)

# The secret is the only thing standing between a stranger and a token that
# says "I am user 1". On the developer's own machine a known default is a
# convenience; on the real database it means anyone who has read this file can
# sign in as anybody, so there it is a refusal to start rather than a warning
# nobody reads.
if SECRET_KEY == _DEV_SECRET and not os.environ.get("DATABASE_URL", "").startswith("sqlite"):
    if os.environ.get("DATABASE_URL"):
        raise RuntimeError(
            "LEAGUE_APP_SECRET_KEY is unset and the app is pointed at a real "
            "database. Set it to a long random string (openssl rand -hex 32) "
            "in the service's environment and deploy again."
        )
ALGORITHM = "HS256"
# A sliding month. The app renews the token quietly every time it opens (see
# POST /auth/refresh), so a player who uses Rally never reaches this date —
# the month only runs out for somebody who stopped opening the app, and then
# the sign-in screen is the right answer anyway.
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 * 30

# The ceiling the quiet renewal may not climb past. However often a token is
# renewed, 90 days after the player actually typed their password (or picked
# their Google account) they type it again. That is what makes it an
# authentication and not a key somebody keeps forever: a phone that was lost,
# lent or sold stops being a signed-in phone within three months.
ABSOLUTE_SESSION_DAYS = 90

# Don't mint a new token on every single app open — once the one in hand is a
# day old is often enough to keep the sliding month ahead of the player, and
# to keep iOS from evicting the stored token as untouched.
RENEW_TOKEN_AFTER_HOURS = 24

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def normalize_email(email: str) -> str:
    """One spelling per address. Addresses are case-insensitive in practice,
    and treating them as case-sensitive was a privilege escalation: is_admin
    compares the user's email to ADMIN_EMAIL with both sides lowered, while
    registration only rejected an exact duplicate — so registering the admin's
    address with one letter capitalised handed out the admin screen, and with
    it every user's email address. Every lookup and every write goes through
    here now."""
    return email.strip().lower()


def hash_password(password: str) -> str:
    """An account opened through Google still has to put something in
    users.hashed_password, which is NOT NULL — a random string nobody will
    ever be asked for. An account opened with a password stores that."""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    """False rather than an exception for anything that is not a hash we
    wrote: a row whose password was never set holds random bytes, and asking
    bcrypt about them must read as "wrong password", not as a server error."""
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), (hashed or "").encode("utf-8"))
    except (ValueError, TypeError):
        return False


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    """`auth_at` is the moment the player actually proved who they are, and it
    is carried across every quiet renewal untouched — a renewed token says "I
    have been signed in since January", not "I signed in just now". Everything
    that measures the real age of a session reads this, not `iat`."""
    to_encode = data.copy()
    now = datetime.utcnow()
    to_encode.setdefault("auth_at", int(now.timestamp()))
    to_encode.setdefault("iat", int(now.timestamp()))
    expire = now + (expires_delta or timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def _session_age(payload: dict) -> Optional[timedelta]:
    """How long ago this session's owner last signed in for real, or None for a
    token minted before `auth_at` existed. Those are left alone: they carry
    their own expiry and will be replaced by a renewed one on the next open."""
    auth_at = payload.get("auth_at")
    if auth_at is None:
        return None
    try:
        return datetime.utcnow() - datetime.utcfromtimestamp(int(auth_at))
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def renew_access_token(token: str) -> Optional[str]:
    """A fresh token for the same session, or None when there is nothing to do
    — the one in hand is young enough, or the session has run its three months
    and the player has to sign in again (which `get_current_user` is already
    turning away)."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        return None

    age = _session_age(payload)
    if age is not None and age > timedelta(days=ABSOLUTE_SESSION_DAYS):
        return None

    issued_at = payload.get("iat")
    if issued_at is not None:
        try:
            minted = datetime.utcfromtimestamp(int(issued_at))
        except (TypeError, ValueError, OverflowError, OSError):
            minted = None
        if minted and datetime.utcnow() - minted < timedelta(hours=RENEW_TOKEN_AFTER_HOURS):
            return None

    data = {"sub": payload["sub"]}
    if payload.get("auth_at") is not None:
        data["auth_at"] = payload["auth_at"]
    return create_access_token(data)


def get_current_user(
    token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)
) -> models.User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id = payload.get("sub")
        if user_id is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception

    # Three months since the player last proved who they are is the end of the
    # session, however recently the token itself was renewed.
    age = _session_age(payload)
    if age is not None and age > timedelta(days=ABSOLUTE_SESSION_DAYS):
        raise credentials_exception

    user = db.query(models.User).filter(models.User.id == int(user_id)).first()
    if user is None or user.deleted_at is not None:
        raise credentials_exception
    # A banned account is not a signed-in account. 401 rather than 403 so the
    # app clears the token and shows the sign-in screen, where the message
    # belongs — every other screen would be a half-working app.
    if user.banned_at is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="החשבון הזה נחסם.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def require_active(user: models.User) -> None:
    """For the actions a suspended player may not take: inviting somebody,
    joining something, reporting a score. Reading is still allowed — a pause
    is not a door locked from the inside."""
    if user.suspended_until and user.suspended_until > datetime.utcnow():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="החשבון שלך מושהה עד {date}.".format(
                date=user.suspended_until.strftime("%d.%m")
            ),
        )
