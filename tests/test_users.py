"""CMS accounts: who may manage whom, passwords by one-time link, ending sessions, and the last Super Admin."""

import threading
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.db.session import SessionLocal
from app.modules.audit.model import AuditLog
from app.modules.auth.model import PasswordLink, UserSession
from app.modules.auth.service import AuthenticatedUser, access_of, utc_now
from app.modules.roles.model import Permission, Role, RolePermission, UserRole
from app.modules.users import service
from app.modules.users.model import User
from app.modules.users.schemas import UserUpdate


USERS = "/api/v1/admin/users"
AUTH = "/api/v1/auth"
NEW = {"full_name": "New Editor", "email": "New@Example.com", "role": "editor"}
STRONG = "a-long-unique-passphrase"


@pytest.fixture
def owner(make_user, login):
    user = make_user("super_admin", email="owner@example.com")
    assert login("owner@example.com").status_code == 200
    return user


def actions(db) -> list[str]:
    db.rollback()
    return list(db.scalars(select(AuditLog.action).order_by(AuditLog.id)))


def use_link(client, token, password=STRONG):
    return client.post(f"{AUTH}/set-password", json={"token": token, "password": password})


def test_new_account_chooses_its_own_password(client, db, owner, login):
    answer = client.post(USERS, json=NEW)
    assert answer.status_code == 201 and answer.headers["cache-control"] == "no-store"
    user, link = answer.json()["user"], answer.json()["password_link"]
    assert (user["email"], user["roles"], user["is_active"], user["last_login_at"]) == ("new@example.com", ["editor"], True, None)
    stored = db.scalar(select(PasswordLink))
    assert stored.token_hash != link["token"] and "password" not in str(user)

    assert use_link(client, link["token"], "short").status_code == 422
    assert use_link(client, link["token"], "a" * 20).status_code == 422
    assert use_link(client, "x" * 43).status_code == 400
    assert use_link(client, link["token"]).status_code == 204
    assert use_link(client, link["token"]).status_code == 400  # once only

    assert login("new@example.com", STRONG).json()["roles"] == ["editor"]
    assert actions(db) == ["user.created", "user.password_set"]
    for entry in db.scalars(select(AuditLog)):
        assert "@" not in str(entry.changes) and link["token"] not in str(entry.changes)


@pytest.mark.parametrize(
    ("change", "status"),
    [({"role": "nobody"}, 409), ({"role": "individual_member"}, 409), ({"email": "nobody"}, 422), ({"full_name": " "}, 422),
     ({"full_name": "<b>x</b>"}, 422), ({"email": "OWNER@example.com"}, 409), ({"is_active": True}, 422)],
)
def test_bad_accounts_are_refused(client, db, owner, change, status):
    db.add(Role(code="individual_member", name="Individual member"))
    db.commit()
    assert client.post(USERS, json={**NEW, **change}).status_code == status
    db.rollback()
    assert [u.id for u in db.scalars(select(User))] == [owner.id]


def test_list_shows_cms_accounts_only(client, db, owner, make_user):
    editor = make_user("editor", email="e@example.com")
    make_user("publisher", email="p@example.com", active=False)
    role = Role(code="individual_member", name="Individual member")
    member = make_user(email="member@example.com")
    db.add(role)
    db.flush()
    db.add(UserRole(user_id=member.id, role_id=role.id))
    db.commit()

    def found(**query):
        return {u["email"] for u in client.get(USERS, params=query).json()["items"]}

    assert found() == {"owner@example.com", "e@example.com", "p@example.com"}
    assert found(role="editor") == {"e@example.com"} and found(is_active=False) == {"p@example.com"}
    assert found(search="E@EX") == {"e@example.com"} and found(search="%") == set()
    assert client.patch(f"{USERS}/{member.id}", json={"role": "editor"}).status_code == 404

    body = client.patch(f"{USERS}/{editor.id}", json={"full_name": "Renamed", "email": "E2@example.com", "role": "publisher"}).json()
    assert (body["full_name"], body["email"], body["roles"]) == ("Renamed", "e2@example.com", ["publisher"])
    assert client.patch(f"{USERS}/{editor.id}", json={"email": "owner@example.com"}).status_code == 409
    entry = db.scalar(select(AuditLog).where(AuditLog.action == "user.updated"))
    assert entry.changes == {"fields": ["full_name", "email"], "role": ["editor", "publisher"]}


def test_deactivating_ends_access_at_once(client, db, owner, make_user, login):
    editor = make_user("editor", email="e@example.com")
    owner_cookie = client.cookies[settings.SESSION_COOKIE_NAME]
    client.cookies.clear()
    login("e@example.com")
    editor_cookie = client.cookies[settings.SESSION_COOKIE_NAME]

    def as_(cookie):
        client.cookies.clear()
        client.cookies.set(settings.SESSION_COOKIE_NAME, cookie)

    as_(owner_cookie)
    token = client.post(f"{USERS}/{editor.id}/password-link").json()["token"]
    assert client.patch(f"{USERS}/{editor.id}", json={"is_active": False}).json()["active_sessions"] == 0
    assert client.post(f"{USERS}/{editor.id}/password-link").status_code == 409
    assert use_link(client, token).status_code == 400
    assert client.patch(f"{USERS}/{editor.id}", json={"is_active": True}).status_code == 200
    as_(editor_cookie)
    assert client.get(f"{AUTH}/me").status_code == 401  # the old session does not come back
    assert login("e@example.com").status_code == 200
    assert actions(db) == ["user.password_link_created", "user.deactivated", "user.activated"]


def test_password_link_and_ending_sessions(client, db, owner, make_user, login):
    editor = make_user("editor", email="e@example.com")
    db.add(UserSession(user_id=editor.id, token_hash="e" * 64, created_at=utc_now(), expires_at=utc_now() + timedelta(hours=1)))
    db.commit()
    assert client.post(f"{USERS}/{editor.id}/end-sessions").json()["active_sessions"] == 0

    first = client.post(f"{USERS}/{editor.id}/password-link").json()["token"]
    second = client.post(f"{USERS}/{editor.id}/password-link").json()["token"]
    assert use_link(client, first).status_code == 400  # a new link replaces the old one
    db.rollback()
    db.scalar(select(PasswordLink)).expires_at = utc_now() - timedelta(seconds=1)
    db.commit()
    assert use_link(client, second).status_code == 400
    third = client.post(f"{USERS}/{editor.id}/password-link").json()["token"]
    assert client.patch(f"{USERS}/{editor.id}", json={"email": "new@example.com"}).status_code == 200
    assert use_link(client, third).status_code == 400  # it may have gone to the old address

    db.add(UserSession(user_id=editor.id, token_hash="f" * 64, created_at=utc_now(), expires_at=utc_now() + timedelta(hours=1)))
    db.commit()
    assert use_link(client, client.post(f"{USERS}/{editor.id}/password-link").json()["token"]).status_code == 204
    db.rollback()
    assert all(s.revoked_at for s in db.scalars(select(UserSession).where(UserSession.user_id == editor.id)))


def test_own_account_is_protected(client, db, owner, make_user):
    make_user("super_admin", email="second@example.com")
    for change in ({"role": "editor"}, {"is_active": False}):
        assert client.patch(f"{USERS}/{owner.id}", json=change).status_code == 409
    assert client.post(f"{USERS}/{owner.id}/password-link").status_code == 409
    assert client.patch(f"{USERS}/{owner.id}", json={"full_name": "Owner", "role": "super_admin", "is_active": True}).status_code == 200
    assert client.post(f"{USERS}/{owner.id}/end-sessions").status_code == 200
    assert client.get(f"{AUTH}/me").status_code == 200  # signed out elsewhere only


def test_no_privilege_escalation(client, db, make_user, login):
    """Even a role that was given `users.manage` by hand cannot reach beyond its own access."""
    owner = make_user("super_admin", email="owner@example.com")
    editor = make_user("editor", email="e@example.com")
    admin = make_user("admin", email="admin@example.com")
    login("admin@example.com")
    assert client.get(USERS).status_code == 200
    assert client.post(USERS, json=NEW).status_code == 403
    assert client.patch(f"{USERS}/{admin.id}", json={"role": "super_admin"}).status_code == 403

    role = db.scalar(select(Role).where(Role.code == "admin"))
    manage = db.scalar(select(Permission).where(Permission.code == "users.manage"))
    db.add(RolePermission(role_id=role.id, permission_id=manage.id))
    db.commit()
    assert client.post(USERS, json={**NEW, "role": "super_admin"}).status_code == 403
    assert client.patch(f"{USERS}/{editor.id}", json={"role": "super_admin"}).status_code == 403
    assert client.patch(f"{USERS}/{owner.id}", json={"is_active": False}).status_code == 403
    assert client.patch(f"{USERS}/{owner.id}", json={"email": "mine@example.com"}).status_code == 403
    assert client.post(f"{USERS}/{owner.id}/password-link").status_code == 403
    assert client.post(f"{USERS}/{owner.id}/end-sessions").status_code == 403
    assert client.patch(f"{USERS}/{editor.id}", json={"role": "publisher"}).status_code == 200

    # A role with one permission that the person does not have
    audit = db.scalar(select(Permission).where(Permission.code == "audit.view"))
    db.delete(db.get(RolePermission, (role.id, audit.id)))
    auditor = Role(code="auditor", name="Auditor")
    db.add(auditor)
    db.flush()
    access = db.scalar(select(Permission).where(Permission.code == "admin.access"))
    db.add_all(RolePermission(role_id=auditor.id, permission_id=p.id) for p in (access, audit))
    db.commit()
    assert client.patch(f"{USERS}/{editor.id}", json={"role": "auditor"}).status_code == 403


def test_two_super_admins_cannot_remove_each_other_at_once(db, make_user):
    users = [make_user("super_admin", email=f"s{i}@example.com") for i in range(2)]
    ids = [user.id for user in users]
    people = [AuthenticatedUser(user, 0, *access_of(db, user.id)) for user in users]
    db.commit()  # keeps the loaded accounts usable in the threads
    start, outcomes = threading.Barrier(2), []

    def remove(me, other):
        with SessionLocal() as session:
            start.wait()
            try:
                service.update_user(session, me, other, UserUpdate(is_active=False))
                outcomes.append("done")
            except service.Refused:
                session.rollback()
                outcomes.append("refused")

    threads = [threading.Thread(target=remove, args=(people[i], ids[1 - i])) for i in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(outcomes) == ["done", "refused"]
    assert len(db.scalars(select(User).where(User.is_active.is_(True))).all()) == 1


def test_the_last_super_admin_stays(db, make_user):
    """The rule itself, for someone other than the account's owner."""
    last = make_user("super_admin", email="last@example.com")
    make_user("super_admin", email="gone@example.com", active=False)
    with pytest.raises(service.Refused, match="last active Super Admin"):
        service._keep_a_super_admin(db, last)


def test_change_own_password(client, db, make_user, login):
    make_user("editor")
    login()
    other = client.cookies[settings.SESSION_COOKIE_NAME]
    client.cookies.clear()
    login()
    change = lambda current, new: client.post(f"{AUTH}/change-password", json={"current_password": current, "password": new})  # noqa: E731
    assert change("wrong", STRONG).status_code == 400
    assert change("correct-horse-battery", "short").status_code == 422
    assert change("correct-horse-battery", STRONG).status_code == 204
    assert client.get(f"{AUTH}/me").status_code == 200
    client.cookies.clear()
    client.cookies.set(settings.SESSION_COOKIE_NAME, other)
    assert client.get(f"{AUTH}/me").status_code == 401
    assert login().status_code == 401 and login(password=STRONG).status_code == 200
    for _ in range(settings.LOGIN_MAX_FAILURES_PER_EMAIL):
        assert change("wrong", "another-long-passphrase").status_code == 400
    assert change(STRONG, "another-long-passphrase").status_code == 429
    client.cookies.clear()
    assert change(STRONG, "another-long-passphrase").status_code == 401
