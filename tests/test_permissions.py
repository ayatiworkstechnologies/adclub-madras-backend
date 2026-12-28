import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import settings
from app.main import app
from app.modules.auth.dependencies import require_permission
from app.modules.roles.model import Permission, Role, RolePermission
from app.modules.roles.permissions import PERMISSION_NAMES, ROLE_DEFINITIONS, PermissionCode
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


# What each admin endpoint needs besides `admin.access`. A new endpoint must be added here.
C = "/content/pages/{slug}"
NEEDS = {
    "": ("GET /dashboard/summary",),
    "content.view": (
        "GET /content/pages", f"GET {C}", f"GET {C}/preview", f"GET {C}/collections/{{name}}", f"GET {C}/sections/{{key}}",
        f"GET {C}/sections/{{key}}/revisions", f"GET {C}/sections/{{key}}/revisions/{{number}}",
    ),
    "content.edit": (
        f"POST {C}/collections/{{name}}/records", f"PUT {C}/collections/{{name}}/order", f"PUT {C}/sections/{{key}}",
        f"DELETE {C}/sections/{{key}}", f"POST {C}/sections/{{key}}/revisions/{{number}}/restore",
    ),
    "content.publish": (
        f"POST {C}/refresh", f"POST {C}/publish", f"POST {C}/collections/{{name}}/order/publish",
        f"POST {C}/sections/{{key}}/publish", f"POST {C}/sections/{{key}}/unpublish", "PUT /media/{asset_id}/visibility",
    ),
    "media.view": ("GET /media", "GET /media/limits", "GET /media/{asset_id}", "GET /media/{asset_id}/files/{variant}"),
    "media.upload": ("POST /media", "PATCH /media/{asset_id}"),
    "media.delete": ("DELETE /media/{asset_id}",),
    "jobs.manage": ("POST /enquiries/{enquiry_id}/job", "POST /enquiries/{enquiry_id}/job/reject"),
    "enquiries.view": (
        "GET /enquiries", "GET /pgda/leads", "GET /pgda/leads/{enquiry_id}", "GET /pgda/staff", "GET /pgda/filters", "GET /pgda/reports",
        "GET /pgda/reports/export", "GET /meta/status", "GET /meta/report", "GET /meta/report/export", "GET /meta/campaigns/{campaign_id}",
    ),
    "enquiries.manage": (
        "PATCH /enquiries/{enquiry_id}", "DELETE /enquiries/{enquiry_id}", "GET /pgda/leads/export", "PATCH /pgda/leads/{enquiry_id}",
        "POST /pgda/leads/{enquiry_id}/notes",
    ),
    "users.view": ("GET /users", "GET /roles", "GET /permissions"),
    "users.manage": (
        "POST /users", "PATCH /users/{user_id}", "POST /users/{user_id}/password-link", "POST /users/{user_id}/end-sessions",
    ),
    "audit.view": ("GET /audit-logs", "GET /audit-logs/filters"),
    "settings.manage": ("GET /meta/settings", "POST /meta/sync", "POST /meta/links", "DELETE /meta/links/{link_id}", "GET /meta/credentials", "PUT /meta/credentials", "DELETE /meta/credentials"),
}


@pytest.mark.parametrize("role", list(ROLE_DEFINITIONS))
def test_every_endpoint_follows_the_permission_matrix(client, make_user, login, role):
    """Each role is refused exactly where its permissions say. 404 and 422 mean it got through."""
    expected = {operation: permission for permission, operations in NEEDS.items() for operation in operations}
    assert set(expected) == {f"{method} {path.removeprefix('/api/v1/admin')}" for method, path in admin_operations()}
    granted = {str(code) for code in ROLE_DEFINITIONS[role][2]} | {""}
    make_user(role)
    login()
    for operation, permission in expected.items():
        method, path = operation.split(" ")
        path = path.format(slug="homepage", name="none", key="none", number=1, asset_id=0, variant="web", enquiry_id=0, user_id=0, campaign_id=0, link_id=0)
        answer = client.request(method, f"/api/v1/admin{path}")
        assert (answer.status_code == 403) is (permission not in granted), (role, operation, answer.status_code)


def test_site_settings_need_their_own_permission(client, make_user, login):
    for role in ROLE_DEFINITIONS:
        make_user(role, email=f"{role}@example.com")
        login(f"{role}@example.com")
        allowed = role in ("super_admin", "admin")
        for slug in ("settings", "legal"):
            key = "identity" if slug == "settings" else "terms"
            answer = client.put(f"/api/v1/admin/content/pages/{slug}/sections/{key}", json={"version": 9, "data": {}})
            assert (answer.status_code == 403) is not allowed
            answer = client.post(f"/api/v1/admin/content/pages/{slug}/publish", json={"versions": {key: 9}})
            assert (answer.status_code == 403) is not allowed


def test_the_matrix_names_every_permission(client, make_user, login):
    make_user("admin")
    login()
    named = {p["code"]: p["name"] for p in client.get("/api/v1/admin/permissions").json()}
    assert named == {str(code): name for code, name in PERMISSION_NAMES.items()}
    for role in client.get(ROLES).json():
        assert set(role["permissions"]) == {str(code) for code in ROLE_DEFINITIONS[role["code"]][2]}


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
