"""Accounts of the people who work in the CMS. Accounts of other portals share the table and are
never shown or changed here.

Nobody can give or touch more access than they have: an account is managed only by someone whose
permissions include all of its own, and a Super Admin only by another Super Admin. Every change
first locks the Super Admin role, so that two of them cannot remove each other at once."""

import secrets
from datetime import timedelta

from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import generate_session_token, hash_password, hash_session_token, verify_password
from app.modules.audit.service import record
from app.modules.auth.model import LoginAttempt, PasswordLink, UserSession
from app.modules.auth.service import AuthenticatedUser, access_of, check_throttle, revoke_user_sessions, utc_now
from app.modules.roles.model import Permission, Role, RolePermission, UserRole
from app.modules.roles.permissions import SUPER_ADMIN, PermissionCode
from app.modules.users.model import User
from app.modules.users.schemas import PasswordLinkResponse, UserCreate, UserItem, UserPage, UserUpdate


LINK_LIFETIME = timedelta(hours=48)
EMAIL_TAKEN = "Another account already uses this email address."

# The codes of someone's roles, and of their permissions
Access = tuple[frozenset[str], frozenset[str]]


class Refused(Exception):
    """The message is for the person who tried."""


class NotAllowed(Refused):
    """More access than the person has would be needed."""


class LinkInvalid(Exception):
    pass


class WrongPassword(Exception):
    pass


# --- Reading ---------------------------------------------------------------

def cms_role_ids():
    return (
        select(RolePermission.role_id)
        .join(Permission, Permission.id == RolePermission.permission_id)
        .where(Permission.code == PermissionCode.ADMIN_ACCESS)
    )


def cms_user_ids():
    """Leaves out other portals' users, who share the same table."""
    return select(UserRole.user_id).where(UserRole.role_id.in_(cms_role_ids()))


def live_session():
    return UserSession.revoked_at.is_(None), UserSession.expires_at > utc_now()


def _present(db: Session, users: list[User]) -> list[UserItem]:
    ids = [user.id for user in users]
    roles: dict[int, list[str]] = {}
    for user_id, code in db.execute(
        select(UserRole.user_id, Role.code)
        .join(Role, Role.id == UserRole.role_id)
        .where(UserRole.user_id.in_(ids), Role.id.in_(cms_role_ids()))
        .order_by(Role.id)
    ):
        roles.setdefault(user_id, []).append(code)
    sessions = {
        user_id: count
        for user_id, count in db.execute(
            select(UserSession.user_id, func.count())
            .where(UserSession.user_id.in_(ids), *live_session())
            .group_by(UserSession.user_id)
        )
    }
    return [
        UserItem(
            id=user.id,
            full_name=user.full_name,
            email=user.email,
            roles=roles.get(user.id, []),
            is_active=user.is_active,
            active_sessions=sessions.get(user.id, 0) if user.is_active else 0,
            last_login_at=user.last_login_at,
            created_at=user.created_at,
        )
        for user in users
    ]


def present(db: Session, user: User) -> UserItem:
    return _present(db, [user])[0]


def list_users(
    db: Session, page: int, page_size: int, search: str = "", role: str | None = None, is_active: bool | None = None
) -> UserPage:

    conditions = [User.id.in_(cms_user_ids())]
    if search := search.strip():
        conditions.append(or_(*(c.contains(search, autoescape=True) for c in (User.full_name, User.email))))
    if role:
        conditions.append(
            User.id.in_(select(UserRole.user_id).join(Role, Role.id == UserRole.role_id).where(Role.code == role))
        )
    if is_active is not None:
        conditions.append(User.is_active.is_(is_active))

    users = list(
        db.scalars(
            select(User)
            .where(*conditions)
            .order_by(User.full_name, User.id)
            .limit(page_size)
            .offset((page - 1) * page_size)
        )
    )
    return UserPage(
        items=_present(db, users),
        total=db.scalar(select(func.count()).select_from(User).where(*conditions)),
        page=page,
        page_size=page_size,
    )


def find_user(db: Session, user_id: int) -> User | None:
    return db.scalar(select(User).where(User.id == user_id, User.id.in_(cms_user_ids())))


# --- Rules -----------------------------------------------------------------

def _begin(db: Session, identity: AuthenticatedUser) -> Access:
    """Makes changes to accounts wait for each other, and reads again what the person may do:
    somebody may have taken it away while they waited. The lock starts a new transaction, so
    everything read afterwards is at least as new."""
    db.commit()
    db.scalar(select(Role.id).where(Role.code == SUPER_ADMIN).with_for_update())
    active = db.scalar(select(User.is_active).where(User.id == identity.user.id))
    mine = access_of(db, identity.user.id)
    if not active or PermissionCode.USERS_MANAGE not in mine[1]:
        raise NotAllowed("Your role does not allow this.")
    return mine


def _needs_at_least(mine: Access, access: Access) -> None:
    roles, permissions = access
    if not mine[1].issuperset(permissions) or (SUPER_ADMIN in roles and SUPER_ADMIN not in mine[0]):
        raise NotAllowed("You cannot give or manage more access than your own.")


def _role(db: Session, mine: Access, code: str) -> Role:
    role = db.scalar(select(Role).where(Role.code == code, Role.id.in_(cms_role_ids())))
    if role is None:
        raise Refused("Choose a role from the list.")
    granted = db.scalars(
        select(Permission.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(RolePermission.role_id == role.id)
    )
    _needs_at_least(mine, (frozenset({role.code}), frozenset(granted)))
    return role


def _lock_target(db: Session, mine: Access, user_id: int) -> User:
    user = db.scalar(
        select(User).where(User.id == user_id).with_for_update().execution_options(populate_existing=True)
    )
    _needs_at_least(mine, access_of(db, user_id))
    return user


def _keep_a_super_admin(db: Session, losing: User) -> None:
    others = db.scalar(
        select(func.count())
        .select_from(User)
        .join(UserRole, UserRole.user_id == User.id)
        .join(Role, Role.id == UserRole.role_id)
        .where(Role.code == SUPER_ADMIN, User.is_active.is_(True), User.id != losing.id)
    )
    if not others:
        raise Refused("This is the last active Super Admin. Make someone else a Super Admin first.")


# --- Changing accounts -----------------------------------------------------

def _new_link(db: Session, user: User) -> PasswordLinkResponse:
    """Replaces any earlier link."""
    token, now = generate_session_token(), utc_now()
    db.execute(delete(PasswordLink).where(PasswordLink.user_id == user.id))
    db.add(
        PasswordLink(
            user_id=user.id, token_hash=hash_session_token(token), created_at=now, expires_at=now + LINK_LIFETIME
        )
    )
    return PasswordLinkResponse(token=token, expires_at=now + LINK_LIFETIME)


def create_user(db: Session, identity: AuthenticatedUser, new: UserCreate) -> tuple[UserItem, PasswordLinkResponse]:
    """Adds an account. Its owner chooses the password with the link."""
    role = _role(db, _begin(db, identity), new.role)
    # Nobody knows this password, so only the link opens the account.
    user = User(full_name=new.full_name, email=new.email, password_hash=hash_password(secrets.token_urlsafe(32)))
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise Refused(EMAIL_TAKEN) from None
    db.add(UserRole(user_id=user.id, role_id=role.id))
    link = _new_link(db, user)
    record(db, identity, "user.created", "user", user.id, {"role": role.code})
    db.commit()
    db.refresh(user)
    return present(db, user), link


def update_user(db: Session, identity: AuthenticatedUser, user_id: int, update: UserUpdate) -> UserItem:
    mine = _begin(db, identity)
    user = _lock_target(db, mine, user_id)
    sent = update.model_dump(exclude_unset=True)
    held = present(db, user).roles

    fields = [name for name in ("full_name", "email") if name in sent and sent[name] != getattr(user, name)]
    changes_role = "role" in sent and held != [sent["role"]]
    switches = "is_active" in sent and sent["is_active"] != user.is_active

    if user.id == identity.user.id and (changes_role or switches):
        raise Refused("You cannot change your own role or deactivate yourself.")
    role = _role(db, mine, sent["role"]) if changes_role else None
    if SUPER_ADMIN in held and user.is_active and (switches or (role and role.code != SUPER_ADMIN)):
        _keep_a_super_admin(db, user)

    for name in fields:
        setattr(user, name, sent[name])
    if "email" in fields:
        # A link may have been sent to the old address.
        db.execute(delete(PasswordLink).where(PasswordLink.user_id == user.id))
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise Refused(EMAIL_TAKEN) from None

    logged: dict = {"fields": fields} if fields else {}
    if role:
        # Roles of other portals stay.
        db.execute(delete(UserRole).where(UserRole.user_id == user.id, UserRole.role_id.in_(cms_role_ids())))
        db.add(UserRole(user_id=user.id, role_id=role.id))
        logged["role"] = [", ".join(held), role.code]
    if logged:
        record(db, identity, "user.updated", "user", user.id, logged)
    if switches:
        user.is_active = sent["is_active"]
        if not user.is_active:
            revoke_user_sessions(db, user.id)
            db.execute(delete(PasswordLink).where(PasswordLink.user_id == user.id))
        record(db, identity, "user.activated" if user.is_active else "user.deactivated", "user", user.id)
    db.commit()
    return present(db, user)


def create_password_link(db: Session, identity: AuthenticatedUser, user_id: int) -> PasswordLinkResponse:
    """The present password works until the link is used."""
    user = _lock_target(db, _begin(db, identity), user_id)
    if user.id == identity.user.id:
        raise Refused("Change your own password from the account menu.")
    if not user.is_active:
        raise Refused("Activate this account first.")
    link = _new_link(db, user)
    record(db, identity, "user.password_link_created", "user", user.id)
    db.commit()
    return link


def end_sessions(db: Session, identity: AuthenticatedUser, user_id: int) -> UserItem:
    """Signs the account out everywhere; one's own account, everywhere else."""
    user = _lock_target(db, _begin(db, identity), user_id)
    revoke_user_sessions(db, user.id, keep=identity.session_id if user.id == identity.user.id else None)
    record(db, identity, "user.sessions_ended", "user", user.id)
    db.commit()
    return present(db, user)


# --- Passwords -------------------------------------------------------------

def _store_password(db: Session, user: User, password: str, action: str, keep_session: int | None = None) -> None:
    user.password_hash = hash_password(password)
    db.execute(delete(PasswordLink).where(PasswordLink.user_id == user.id))
    db.execute(delete(LoginAttempt).where(LoginAttempt.email == user.email))
    revoke_user_sessions(db, user.id, keep=keep_session)
    owner = AuthenticatedUser(user=user, session_id=0, roles=frozenset(), permissions=frozenset())
    record(db, owner, action, "user", user.id)
    db.commit()


def set_password(db: Session, token: str, password: str) -> None:
    """Uses up a link, and signs the account out everywhere."""
    link = db.scalar(
        select(PasswordLink)
        .where(PasswordLink.token_hash == hash_session_token(token), PasswordLink.expires_at > utc_now())
        .with_for_update()
    )
    user = db.get(User, link.user_id) if link else None
    if user is None or not user.is_active:
        raise LinkInvalid
    _store_password(db, user, password, "user.password_set")


def change_password(db: Session, identity: AuthenticatedUser, current: str, password: str, ip: str | None) -> None:
    """Keeps this session and ends the others. Wrong guesses count as failed logins."""
    user = identity.user
    check_throttle(db, user.email, ip)
    if not verify_password(current, user.password_hash):
        db.add(LoginAttempt(email=user.email, ip_address=ip, created_at=utc_now()))
        db.commit()
        raise WrongPassword
    _store_password(db, user, password, "user.password_changed", keep_session=identity.session_id)
