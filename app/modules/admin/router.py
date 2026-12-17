from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select

from app.modules.auth.dependencies import DbSession, require_permission
from app.modules.content.router import router as content_router
from app.modules.dashboard.router import router as dashboard_router
from app.modules.enquiries.router import router as enquiries_router
from app.modules.media.router import router as media_router
from app.modules.roles.model import Permission, Role, RolePermission
from app.modules.roles.permissions import PermissionCode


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
