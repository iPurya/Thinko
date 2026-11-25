"""Passwords, input validation and "who is this visitor?".

A visitor is identified by a signed session cookie (Starlette's
SessionMiddleware). The cookie holds either a registered user's id or a
guest's id and nickname. Nobody can edit the cookie because it is signed
with SECRET_KEY.
"""

import re
from dataclasses import dataclass

from pwdlib import PasswordHash
from sqlmodel import Session
from starlette.requests import HTTPConnection

from app.models import User

# Argon2 is the modern recommended algorithm for hashing passwords.
password_hasher = PasswordHash.recommended()

USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_]{3,20}$")


@dataclass(frozen=True)
class PlayerIdentity:
    """Who the current visitor is, for both registered users and guests."""

    id: str               # "user-5" or "guest-<random hex>"; unique per person
    name: str             # what other players see
    is_guest: bool
    user_id: int | None   # database id for registered users, None for guests


def hash_password(password: str) -> str:
    """Turn a plain password into a safe hash for storing in the database."""
    return password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Check a plain password against a stored hash."""
    return password_hasher.verify(password, password_hash)


def validate_username(username: str) -> str | None:
    """Return an error message if the username is not allowed, else None."""
    if not USERNAME_PATTERN.match(username):
        return "Username must be 3–20 characters: letters, digits or underscore."
    return None


def validate_password(password: str) -> str | None:
    """Return an error message if the password is too short, else None."""
    if len(password) < 4:
        return "Password must be at least 4 characters."
    return None


def validate_nickname(nickname: str) -> str | None:
    """Return an error message if a guest nickname is not allowed, else None."""
    if not 2 <= len(nickname) <= 20:
        return "Nickname must be 2–20 characters."
    return None


def get_current_player(conn: HTTPConnection, session: Session) -> PlayerIdentity | None:
    """Read the session cookie and return who is visiting, or None if nobody is logged in.

    `conn` can be a normal Request or a WebSocket: both carry the session.
    """
    user_id = conn.session.get("user_id")
    if user_id is not None:
        user = session.get(User, user_id)
        if user is None:  # the account no longer exists
            return None
        return PlayerIdentity(id=f"user-{user.id}", name=user.username, is_guest=False, user_id=user.id)

    guest_id = conn.session.get("guest_id")
    guest_name = conn.session.get("guest_name")
    if guest_id and guest_name:
        return PlayerIdentity(id=f"guest-{guest_id}", name=guest_name, is_guest=True, user_id=None)

    return None
