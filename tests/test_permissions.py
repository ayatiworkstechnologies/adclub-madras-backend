import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import settings
from app.main import app
from app.modules.auth.dependencies import require_permission
from app.modules.roles.model import Permission, Role, RolePermission
from app.modules.roles.permissions import PERMISSION_NAMES, PermissionCode
from app.modules.roles.seed import seed_roles


ROLES = "/api/v1/admin/roles"


def admin_operations():
    for path, methods in app.openapi()["paths"].items():
        if path.startswith("/api/v1/admin"):
            for method in methods:
                yield method.upper(), path


def test_every_admin_endpoint_requires_cms_access(client, make_user, login):
    """Covers future endpoints too: it walks the live route table."""
    operations = list(admin_operations())
    assert operations
    for method, path in operations:
        assert client.request(method, path).status_code == 401, path

    make_user()  # signed in, but no role
    login()
    for method, path in operations:
        assert client.request(method, path).status_code == 403, path


@pytest.mark.parametrize(
    ("role", "expected"),
    [("super_admin", 200), ("admin", 200), ("publisher", 403), ("editor", 403)],
)
def test_role_permissions_are_enforced(client, make_user, login, role, expected):
    make_user(role)
    login()
    assert client.get(ROLES).status_code == expected


@pytest.mark.parametrize(("role", "expected"), [("publisher", 200), ("editor", 403)])
def test_only_publishers_can_publish(client, make_user, login, role, expected):
    make_user(role)
    login()

    probe = FastAPI()

    @probe.post("/publish")
    def publish(user=Depends(require_permission(PermissionCode.CONTENT_PUBLISH))):
        return {"ok": True}

    cookie = client.cookies[settings.SESSION_COOKIE_NAME]
    with TestClient(probe, cookies={settings.SESSION_COOKIE_NAME: cookie}) as probe_client:
        assert probe_client.post("/publish").status_code == expected


def test_removing_a_permission_applies_immediately(client, make_user, login, db):
    make_user("admin")
    login()
    assert client.get(ROLES).status_code == 200

    role_id = db.scalar(select(Role.id).where(Role.code == "admin"))
    permission_id = db.scalar(select(Permission.id).where(Permission.code == "users.view"))
    db.delete(db.get(RolePermission, (role_id, permission_id)))
    db.commit()
    assert client.get(ROLES).status_code == 403


def test_public_endpoints_need_no_session(client):
    assert client.get("/").status_code == 200
    assert client.get("/api/v1/health").status_code == 200
    assert client.get("/api/v1/health/database").status_code == 200


def test_seed_is_idempotent_and_keeps_other_roles(db):
    assert set(PERMISSION_NAMES) == set(PermissionCode)
    db.add(Role(code="individual_member", name="Individual member"))
    db.commit()

    assert seed_roles(db) == {"permissions": 0, "roles": 0, "grants": 0}
    assert db.scalar(select(func.count()).select_from(Role)) == 5
