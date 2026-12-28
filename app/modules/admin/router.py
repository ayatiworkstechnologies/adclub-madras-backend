from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select

from app.modules.audit.router import router as audit_router
from app.modules.auth.dependencies import DbSession, require_permission
from app.modules.content.router import router as content_router
from app.modules.dashboard.router import router as dashboard_router
from app.modules.enquiries.leads_router import router as pgda_router
from app.modules.enquiries.router import router as enquiries_router
from app.modules.media.router import router as media_router
from app.modules.meta_ads.router import router as meta_router
from app.modules.roles.model import Permission, Role, RolePermission
from app.modules.roles.permissions import PermissionCode
from app.modules.users.router import router as users_router


# Every admin endpoint is mounted here, so none can be reached without CMS access.
# Individual endpoints add their own, narrower permission.
router = APIRouter(
    prefix="/admin",
    tags=["Admin"],
    dependencies=[Depends(require_permission(PermissionCode.ADMIN_ACCESS))],
)

router.include_router(dashboard_router)
router.include_router(media_router)
router.include_router(content_router)
router.include_router(enquiries_router)
router.include_router(pgda_router)
router.include_router(meta_router)
router.include_router(users_router)
router.include_router(audit_router)


class PermissionResponse(BaseModel):

    code: str
    name: str


@router.get("/permissions", dependencies=[Depends(require_permission(PermissionCode.USERS_VIEW))])
def list_permissions(db: DbSession) -> list[PermissionResponse]:
    """Every permission of the CMS, with the words that describe it."""
    return [
        PermissionResponse(code=p.code, name=p.name)
        for p in db.scalars(select(Permission).where(Permission.code.in_(list(PermissionCode))).order_by(Permission.id))
    ]


class RoleResponse(BaseModel):

    code: str
    name: str
    description: str | None
    permissions: list[str]


@router.get("/roles", dependencies=[Depends(require_permission(PermissionCode.USERS_VIEW))])
def list_roles(db: DbSession) -> list[RoleResponse]:

    granted: dict[int, list[str]] = {}
    for role_id, code in db.execute(
        select(RolePermission.role_id, Permission.code)
        .join(Permission, Permission.id == RolePermission.permission_id)
        .order_by(Permission.code)
    ):
        granted.setdefault(role_id, []).append(code)

    return [
        RoleResponse(
            code=role.code,
            name=role.name,
            description=role.description,
            permissions=granted.get(role.id, []),
        )
        for role in db.scalars(select(Role).order_by(Role.id))
    ]
