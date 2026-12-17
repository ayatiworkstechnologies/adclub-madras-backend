from datetime import datetime, timedelta

import pytest

from app.modules.auth.model import LoginAttempt, UserSession
from app.modules.auth.service import utc_now
from app.modules.roles.model import Role, UserRole


SUMMARY = "/api/v1/admin/dashboard/summary"


def test_requires_cms_access(client, make_user, login):
    assert client.get(SUMMARY).status_code == 401
    make_user()
    login()
    assert client.get(SUMMARY).status_code == 403


@pytest.mark.parametrize(
    ("role", "sees_organisation"),
    [("super_admin", True), ("admin", True), ("publisher", False), ("editor", False)],
)
def test_sections_follow_permissions(client, make_user, login, role, sees_organisation):
    make_user(role)
    login()
    body = client.get(SUMMARY).json()
    assert (body["accounts"] is not None) is sees_organisation
    assert (body["security"] is not None) is sees_organisation
    assert body["own_access"]["active_sessions"] == 1
    assert ("Publish and unpublish content" in body["own_access"]["permissions"]) is (role != "editor")


def test_figures_match_the_database(client, make_user, login, db):
    admin = make_user("admin")
    make_user("editor", email="disabled@example.com", active=False)

    # Another portal's user must not count as a CMS account.
    member_role = Role(code="individual_member", name="Individual member")
    member = make_user(email="member@example.com")
    db.add(member_role)
    db.flush()
    db.add(UserRole(user_id=member.id, role_id=member_role.id))
    member.last_login_at = utc_now()
    now = utc_now()
    db.add_all(
        [
            UserSession(user_id=member.id, token_hash="m" * 64, created_at=now, expires_at=now + timedelta(hours=1)),
            UserSession(user_id=admin.id, token_hash="r" * 64, created_at=now, expires_at=now + timedelta(hours=1), revoked_at=now),
            LoginAttempt(email="x@example.com", created_at=now),
        ]
    )
    db.commit()
    login()
    db.add(LoginAttempt(email="old@example.com", created_at=now - timedelta(days=1)))
    db.commit()

    response = client.get(SUMMARY)
    assert response.headers["cache-control"] == "no-store"
    body = response.json()

    accounts = body["accounts"]
    assert (accounts["total"], accounts["disabled"]) == (2, 1)
    assert {r["code"]: r["accounts"] for r in accounts["by_role"]} == {
        "super_admin": 0,
        "admin": 1,
        "publisher": 0,
        "editor": 1,
    }
    assert [(u["id"], u["roles"]) for u in accounts["recent_sign_ins"]] == [(admin.id, ["Admin"])]
    assert body["security"] == {
        "accounts_signed_in": 1,
        "failed_logins": 1,
        "failed_logins_window_minutes": 15,
    }
    assert datetime.fromisoformat(body["own_access"]["session_expires_at"]).utcoffset() == timedelta(0)
    assert "password" not in response.text and "@" not in response.text


def test_recent_sign_ins_are_newest_first_and_limited(client, make_user, login, db):
    for i in range(6):
        make_user("editor", email=f"e{i}@example.com").last_login_at = utc_now() - timedelta(days=i + 1)
    db.commit()
    me = make_user("admin")
    login()
    recent = client.get(SUMMARY).json()["accounts"]["recent_sign_ins"]
    assert len(recent) == 5 and recent[0]["id"] == me.id
    assert [u["last_login_at"] for u in recent] == sorted((u["last_login_at"] for u in recent), reverse=True)
