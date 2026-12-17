from typing import Any

from sqlalchemy.orm import Session

from app.modules.audit.model import AuditLog
from app.modules.auth.service import AuthenticatedUser, utc_now


def record(
    db: Session,
    identity: AuthenticatedUser,
    action: str,
    entity_type: str,
    entity_id: int,
    changes: dict[str, Any] | None = None,
) -> None:
    """Adds an audit entry to the caller's transaction, so both are saved or neither is."""
    db.add(
        AuditLog(
            user_id=identity.user.id,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            changes=changes,
            created_at=utc_now(),
        )
    )
