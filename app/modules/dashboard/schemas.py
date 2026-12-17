from pydantic import BaseModel

from app.common.schemas import UtcDatetime


class OwnAccess(BaseModel):

    session_expires_at: UtcDatetime
    active_sessions: int
    permissions: list[str]


class RoleCount(BaseModel):

    code: str
    name: str
    accounts: int


class RecentSignIn(BaseModel):

    id: int
    full_name: str
    roles: list[str]
    last_login_at: UtcDatetime


class AccountsSummary(BaseModel):
    """CMS accounts only: users whose role grants `admin.access`."""

    total: int
    disabled: int
    by_role: list[RoleCount]
    recent_sign_ins: list[RecentSignIn]


class SecuritySummary(BaseModel):

    accounts_signed_in: int
    failed_logins: int
    failed_logins_window_minutes: int


class DashboardSummary(BaseModel):
    """Sections the caller may not see are null."""

    own_access: OwnAccess
    accounts: AccountsSummary | None
    security: SecuritySummary | None
