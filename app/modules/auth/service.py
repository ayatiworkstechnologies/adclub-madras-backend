import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import (
    DUMMY_PASSWORD_HASH,
    generate_session_token,
    hash_password,
    hash_session_token,
    password_hasher,
    verify_password,
)
from app.modules.auth.model import LoginAttempt, UserSession
from app.modules.roles.model import Permission, Role, RolePermission, UserRole
from app.modules.users.model import User


logger = logging.getLogger(__name__)


class InvalidCredentials(Exception):
    pass


class TooManyAttempts(Exception):
    pass


@dataclass(frozen=True)
class AuthenticatedUser:
    """Identity resolved from a verified session. Shared by all portals."""

    user: User
    session_id: int
    roles: frozenset[str]
    permissions: frozenset[str]


def utc_now() -> datetime:
    """Naive UTC, to the second, matching MySQL DATETIME."""
    return datetime.now(UTC).replace(tzinfo=None, microsecond=0)


def check_throttle(db: Session, email: str, ip: str | None) -> None:

    since = utc_now() - timedelta(minutes=settings.LOGIN_WINDOW_MINUTES)

    def failures(condition) -> int:
        return db.scalar(
            select(func.count())
            .select_from(LoginAttempt)
            .where(condition, LoginAttempt.created_at > since)
        )

    if failures(LoginAttempt.email == email) >= settings.LOGIN_MAX_FAILURES_PER_EMAIL:
        raise TooManyAttempts

    if ip and failures(LoginAttempt.ip_address == ip) >= settings.LOGIN_MAX_FAILURES_PER_IP:
        raise TooManyAttempts


def login(
    db: Session,
    email: str,
    password: str,
    ip: str | None,
    user_agent: str | None,
    previous_token: str | None = None,
) -> tuple[str, AuthenticatedUser]:
    """Verifies credentials and opens a new session. Returns the raw token once."""

    check_throttle(db, email, ip)

    user = db.scalar(select(User).where(User.email == email))
    password_ok = verify_password(password, user.password_hash if user else DUMMY_PASSWORD_HASH)

    # Unknown, wrong password and disabled all look the same to the caller.
    if user is None or not password_ok or not user.is_active:
        db.add(LoginAttempt(email=email, ip_address=ip, created_at=utc_now()))
        db.commit()
        logger.warning("Login failed (user_id=%s, ip=%s)", user.id if user else None, ip)
        raise InvalidCredentials

    now = utc_now()

    if password_hasher.check_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)

    window_start = now - timedelta(minutes=settings.LOGIN_WINDOW_MINUTES)
    db.execute(
        delete(LoginAttempt).where(
            (LoginAttempt.email == email) | (LoginAttempt.created_at <= window_start)
        )
    )
    db.execute(
        delete(UserSession).where(UserSession.user_id == user.id, UserSession.expires_at <= now)
    )

    if previous_token:
        _revoke_token(db, previous_token, now)

    token = generate_session_token()
    db.add(
        UserSession(
            user_id=user.id,
            token_hash=hash_session_token(token),
            created_at=now,
            expires_at=now + timedelta(minutes=settings.SESSION_TTL_MINUTES),
            ip_address=ip,
            user_agent=(user_agent or "")[:255] or None,
        )
    )
    user.last_login_at = now
    db.commit()

    identity = resolve_session(db, token)
    if identity is None:
        raise InvalidCredentials
    logger.info("Login succeeded (user_id=%s, ip=%s)", user.id, ip)
    return token, identity


def resolve_session(db: Session, token: str) -> AuthenticatedUser | None:
    """Returns the identity behind a token, or None unless the session is live
    and its account is active. Roles are read fresh on every request."""

    row = db.execute(
        select(UserSession.id, User)
        .join(User, User.id == UserSession.user_id)
        .where(
            UserSession.token_hash == hash_session_token(token),
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > utc_now(),
            User.is_active.is_(True),
        )
    ).one_or_none()

    if row is None:
        return None

    session_id, user = row

    roles, permissions = access_of(db, user.id)
    return AuthenticatedUser(user=user, session_id=session_id, roles=roles, permissions=permissions)


def access_of(db: Session, user_id: int) -> tuple[frozenset[str], frozenset[str]]:
    """The codes of an account's roles, and of the permissions these grant."""

    roles = db.scalars(
        select(Role.code)
        .join(UserRole, UserRole.role_id == Role.id)
        .where(UserRole.user_id == user_id)
    )
    permissions = db.scalars(
        select(Permission.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .join(UserRole, UserRole.role_id == RolePermission.role_id)
        .where(UserRole.user_id == user_id)
        .distinct()
    )
    return frozenset(roles), frozenset(permissions)


def _revoke_token(db: Session, token: str, now: datetime) -> None:
    db.execute(
        update(UserSession)
        .where(
            UserSession.token_hash == hash_session_token(token),
            UserSession.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )


def logout(db: Session, token: str) -> None:
    _revoke_token(db, token, utc_now())
    db.commit()


def revoke_user_sessions(db: Session, user_id: int, keep: int | None = None) -> None:
    """Signs a user out everywhere, except from the session `keep`. The caller commits."""
    revoked = update(UserSession).where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
    if keep is not None:
        revoked = revoked.where(UserSession.id != keep)
    db.execute(revoked.values(revoked_at=utc_now()))
