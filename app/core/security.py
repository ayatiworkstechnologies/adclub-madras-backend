import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import (
    VerificationError,
    InvalidHashError,
)


password_hasher = PasswordHasher()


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
