from fastapi import APIRouter, Response

from app.modules.auth.dependencies import CurrentUser, DbSession
from app.modules.dashboard.schemas import DashboardSummary
from app.modules.dashboard.service import build_summary


# Mounted on the admin router, which already requires `admin.access`.
router = APIRouter(prefix="/dashboard")


@router.get("/summary")
def dashboard_summary(identity: CurrentUser, db: DbSession, response: Response) -> DashboardSummary:
    response.headers["Cache-Control"] = "no-store"
    return build_summary(db, identity)
