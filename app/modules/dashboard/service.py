from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.modules.audit import reader
from app.modules.auth.model import LoginAttempt, UserSession
from app.modules.auth.service import AuthenticatedUser, utc_now
from app.modules.content import service as content
from app.modules.dashboard.schemas import (
    AccountsSummary,
    ContentSummary,
    DashboardSummary,
    EnquiriesSummary,
    JobSubmissionSummary,
    OwnAccess,
    RecentSignIn,
    RoleCount,
    SecuritySummary,
)
from app.modules.enquiries import jobs
from app.modules.enquiries.model import Enquiry, EnquirySource, EnquiryStatus
from app.modules.enquiries.schemas import JobState
from app.modules.roles.model import Permission, Role, UserRole
from app.modules.roles.permissions import PermissionCode
from app.modules.users.model import User
from app.modules.users.service import cms_role_ids, cms_user_ids, live_session


RECENT_SIGN_INS = 5
RECENT_DRAFTS = 5
RECENT_JOBS = 5
RECENT_ACTIVITY = 8


def _own_access(db: Session, identity: AuthenticatedUser) -> OwnAccess:
    return OwnAccess(
        session_expires_at=db.scalar(
            select(UserSession.expires_at).where(UserSession.id == identity.session_id)
        ),
        active_sessions=db.scalar(
            select(func.count())
            .select_from(UserSession)
            .where(UserSession.user_id == identity.user.id, *live_session())
        ),
        permissions=list(
            db.scalars(
                select(Permission.name)
                .where(Permission.code.in_(identity.permissions))
                .order_by(Permission.id)
            )
        ),
    )


def _accounts(db: Session) -> AccountsSummary:

    is_cms_user = User.id.in_(cms_user_ids())

    def count(*conditions) -> int:
        return db.scalar(select(func.count()).select_from(User).where(is_cms_user, *conditions))

    by_role = db.execute(
        select(Role.code, Role.name, func.count(UserRole.user_id))
        .outerjoin(UserRole, UserRole.role_id == Role.id)
        .where(Role.id.in_(cms_role_ids()))
        .group_by(Role.id)
        .order_by(Role.id)
    )

    recent = list(
        db.scalars(
            select(User)
            .where(is_cms_user, User.last_login_at.is_not(None))
            .order_by(User.last_login_at.desc(), User.id.desc())
            .limit(RECENT_SIGN_INS)
        )
    )
    role_names: dict[int, list[str]] = {}
    for user_id, name in db.execute(
        select(UserRole.user_id, Role.name)
        .join(Role, Role.id == UserRole.role_id)
        .where(UserRole.user_id.in_([user.id for user in recent]))
        .order_by(Role.id)
    ):
        role_names.setdefault(user_id, []).append(name)

    return AccountsSummary(
        total=count(),
        disabled=count(User.is_active.is_(False)),
        by_role=[RoleCount(code=code, name=name, accounts=n) for code, name, n in by_role],
        recent_sign_ins=[
            RecentSignIn(
                id=user.id,
                full_name=user.full_name,
                roles=role_names.get(user.id, []),
                last_login_at=user.last_login_at,
            )
            for user in recent
        ],
    )


def _security(db: Session) -> SecuritySummary:

    window = settings.LOGIN_WINDOW_MINUTES

    return SecuritySummary(
        accounts_signed_in=db.scalar(
            select(func.count(func.distinct(UserSession.user_id)))
            .join(User, User.id == UserSession.user_id)
            .where(
                User.is_active.is_(True),
                UserSession.user_id.in_(cms_user_ids()),
                *live_session(),
            )
        ),
        # Older attempts are purged on login, so only this window is reliable.
        failed_logins=db.scalar(
            select(func.count())
            .select_from(LoginAttempt)
            .where(LoginAttempt.created_at > utc_now() - timedelta(minutes=window))
        ),
        failed_logins_window_minutes=window,
    )


def _enquiries(db: Session) -> EnquiriesSummary:

    def count(*conditions) -> int:
        return db.scalar(select(func.count()).select_from(Enquiry).where(*conditions))

    # Those turned into a listing or turned down are decided; spam never counts. A listing whose
    # draft was deleted waits again, so the state is worked out rather than stored.
    sent = list(
        db.scalars(
            select(Enquiry)
            .where(Enquiry.source == EnquirySource.JOB, Enquiry.status != EnquiryStatus.SPAM)
            .order_by(Enquiry.created_at.desc(), Enquiry.id.desc())
        )
    )
    states = jobs.states(db, sent)
    return EnquiriesSummary(
        new=count(Enquiry.status == EnquiryStatus.NEW),
        jobs_waiting=sum(job.state == JobState.WAITING for job in states.values()),
        recent_jobs=[
            JobSubmissionSummary(id=e.id, title=e.profile, company=e.company, created_at=e.created_at, state=states[e.id].state)
            for e in sent[:RECENT_JOBS]
        ],
    )


def build_summary(db: Session, identity: AuthenticatedUser) -> DashboardSummary:
    granted = identity.permissions
    return DashboardSummary(
        own_access=_own_access(db, identity),
        content=ContentSummary(**content.overview(db, RECENT_DRAFTS)) if PermissionCode.CONTENT_VIEW in granted else None,
        enquiries=_enquiries(db) if PermissionCode.ENQUIRIES_VIEW in granted else None,
        activity=reader.recent(db, RECENT_ACTIVITY) if PermissionCode.AUDIT_VIEW in granted else None,
        accounts=_accounts(db) if PermissionCode.USERS_VIEW in granted else None,
        security=_security(db) if PermissionCode.AUDIT_VIEW in granted else None,
    )
