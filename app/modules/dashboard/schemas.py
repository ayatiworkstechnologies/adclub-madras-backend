from pydantic import BaseModel

from app.common.schemas import UtcDatetime
from app.modules.audit.schemas import AuditItem
from app.modules.content.schemas import SectionStatus
from app.modules.enquiries.schemas import JobState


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


class PublishedCount(BaseModel):

    page_slug: str
    key: str
    label: str
    published: int


class DraftSummary(BaseModel):

    page_slug: str
    page_title: str
    key: str
    label: str
    status: SectionStatus
    updated_at: UtcDatetime | None
    updated_by: str | None


class ContentSummary(BaseModel):

    sections_published: int
    collections: list[PublishedCount]
    # Sections and records with changes that are not on the website
    drafts: int
    recent_drafts: list[DraftSummary]


class JobSubmissionSummary(BaseModel):

    id: int
    title: str
    company: str
    created_at: UtcDatetime
    state: JobState


class EnquiriesSummary(BaseModel):

    new: int
    jobs_waiting: int
    recent_jobs: list[JobSubmissionSummary]


class DashboardSummary(BaseModel):
    """Sections the caller may not see are null."""

    own_access: OwnAccess
    accounts: AccountsSummary | None
    security: SecuritySummary | None
    content: ContentSummary | None
    enquiries: EnquiriesSummary | None
    activity: list[AuditItem] | None
