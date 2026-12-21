from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response

from app.modules.audit import reader
from app.modules.audit.schemas import AuditFilters, AuditPage
from app.modules.auth.dependencies import DbSession, require_permission
from app.modules.roles.permissions import PermissionCode


def no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


# Mounted on the admin router, which already requires `admin.access`. Reading only, on purpose.
router = APIRouter(
    prefix="/audit-logs", dependencies=[Depends(require_permission(PermissionCode.AUDIT_VIEW)), Depends(no_store)]
)


@router.get("")
def list_entries(
    db: DbSession,
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 25,
    search: Annotated[str, Query(max_length=100)] = "",
    module: Annotated[str, Query(max_length=80)] = "",
    action: Annotated[str, Query(max_length=60)] = "",
    administrator: int | None = None,
    days: Annotated[int | None, Query(ge=1, le=3660)] = None,
) -> AuditPage:
    return reader.list_entries(db, page, page_size, search, module, action, administrator, days)


@router.get("/filters")
def get_filters(db: DbSession) -> AuditFilters:
    return reader.filters(db)
