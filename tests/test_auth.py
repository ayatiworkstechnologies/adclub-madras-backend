from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core.config import Settings, settings
from app.core.security import hash_session_token
from app.modules.auth.model import UserSession
from app.modules.auth.service import revoke_user_sessions, utc_now


ME = "/api/v1/auth/me"
LOGOUT = "/api/v1/auth/logout"
COOKIE = settings.SESSION_COOKIE_NAME


def test_valid_admin_login(client, make_user, login, db):
    user = make_user("admin")
    response = login(email="  USER@example.com ")

    assert response.status_code == 200
    body = response.json()
    assert body["roles"] == ["admin"]
    assert "admin.access" in body["permissions"]
    assert "password" not in response.text

    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "path=/" in cookie

    # Only the digest is stored.
    token = client.cookies[COOKIE]
    stored = db.scalar(select(UserSession.token_hash))
    assert stored == hash_session_token(token) != token

    assert client.get(ME).json()["id"] == user.id
    db.refresh(user)
    assert user.last_login_at is not None


def test_cookie_is_secure_outside_development(make_user, login, monkeypatch):
    make_user("admin")
    monkeypatch.setattr(settings, "APP_ENV", "production")
    assert "secure" in login().headers["set-cookie"].lower()


@pytest.mark.parametrize("unsafe", [{"DEBUG": True}, {"SESSION_COOKIE_SECURE": False}])
def test_unsafe_production_settings_are_refused(unsafe):
    with pytest.raises(ValueError):
        Settings(**{"APP_ENV": "production", "DEBUG": False, **unsafe})


def test_invalid_credentials_and_disabled_accounts_look_identical(client, make_user, login):
    make_user("admin")
    make_user("admin", email="disabled@example.com", active=False)

    responses = [
        login(password="wrong-password"),
        login(email="nobody@example.com"),
        login(email="disabled@example.com"),
    ]
    for response in responses:
        assert response.status_code == 401
        assert response.json() == {"detail": "Invalid email or password"}
        assert "set-cookie" not in response.headers


def test_disabling_an_account_ends_its_live_session(client, make_user, login, db):
    user = make_user("admin")
    login()
    assert client.get(ME).status_code == 200

    user.is_active = False
    db.commit()
    assert client.get(ME).status_code == 401


@pytest.mark.parametrize("value", [None, "admin", "super_admin", "x" * 43])
def test_missing_or_forged_cookie_is_rejected(client, make_user, login, value):
    make_user("super_admin")
    login()
    client.cookies.clear()
    if value:
        client.cookies.set(COOKIE, value)
    assert client.get(ME).status_code == 401
    assert client.get("/api/v1/admin/roles").status_code == 401


def test_stored_hash_cannot_be_used_as_a_cookie(client, make_user, login, db):
    make_user("admin")
    login()
    client.cookies.clear()
    client.cookies.set(COOKIE, db.scalar(select(UserSession.token_hash)))
    assert client.get(ME).status_code == 401


def test_expired_session_is_rejected(client, make_user, login, db):
    make_user("admin")
    login()
    db.scalar(select(UserSession)).expires_at = utc_now() - timedelta(seconds=1)
    db.commit()
    assert client.get(ME).status_code == 401


def test_logout_revokes_the_session_server_side(client, make_user, login):
    make_user("admin")
    login()
    token = client.cookies[COOKIE]

    assert client.post(LOGOUT).status_code == 204
    assert COOKIE not in client.cookies

    # Replaying the old cookie must fail.
    client.cookies.set(COOKIE, token)
    assert client.get(ME).status_code == 401


def test_logout_without_a_session_succeeds(client):
    assert client.post(LOGOUT).status_code == 204


def test_new_login_revokes_the_previous_cookie(client, make_user, login):
    make_user("admin")
    login()
    old = client.cookies[COOKIE]
    login()
    assert client.cookies[COOKIE] != old
    client.cookies.clear()
    client.cookies.set(COOKIE, old)
    assert client.get(ME).status_code == 401


def test_revoke_all_sessions(client, make_user, login, db):
    user = make_user("admin")
    login()
    revoke_user_sessions(db, user.id)
    db.commit()
    assert client.get(ME).status_code == 401


def test_repeated_failures_are_throttled(make_user, login):
    make_user("admin")
    for _ in range(settings.LOGIN_MAX_FAILURES_PER_EMAIL):
        assert login(password="wrong-password").status_code == 401
    blocked = login()
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) > 0


def test_failures_are_throttled_per_ip(make_user, login, monkeypatch):
    monkeypatch.setattr(settings, "LOGIN_MAX_FAILURES_PER_IP", 2)
    make_user("admin")
    login(email="a@example.com")
    login(email="b@example.com")
    assert login().status_code == 429


def test_cross_site_writes_are_rejected(client, make_user, login):
    make_user("admin")
    evil = {"Origin": "https://evil.example"}
    body = {"email": "user@example.com", "password": "x"}
    assert client.post("/api/v1/auth/login", json=body, headers=evil).status_code == 403

    login()
    assert client.post(LOGOUT, headers=evil).status_code == 403

    # A session cookie with no Origin at all is refused too.
    del client.headers["origin"]
    assert client.post(LOGOUT).status_code == 403
    assert client.get(ME).status_code == 200
