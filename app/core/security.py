import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import (
    VerificationError,
    InvalidHashError,
)


password_hasher = PasswordHasher()

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 128


def password_problem(password: str) -> str | None:
    """Why this cannot be a password, or None."""
    if not MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH:
        return f"Use {MIN_PASSWORD_LENGTH} to {MAX_PASSWORD_LENGTH} characters"
    if len(set(password)) < 6:
        return "Use more different characters"
    return None


def hash_password(password: str) -> str:
    return password_hasher.hash(password)


def verify_password(
    password: str,
    password_hash: str,
) -> bool:

    try:
        return password_hasher.verify(
            password_hash,
            password,
        )

    except (VerificationError, InvalidHashError):
        return False


# Verified when the account does not exist, so response time does not reveal it.
DUMMY_PASSWORD_HASH = password_hasher.hash(secrets.token_urlsafe(32))


def generate_session_token() -> str:
    return secrets.token_urlsafe(32)


def hash_session_token(token: str) -> str:
    """Only this digest is stored; the raw token lives in the browser cookie."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
