from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import get_db
from app.modules.auth.service import AuthenticatedUser, resolve_session


DbSession = Annotated[Session, Depends(get_db)]


def get_current_user(request: Request, db: DbSession) -> AuthenticatedUser:
    """Requires a live session. Use for endpoints open to any signed-in user."""

    token = request.cookies.get(settings.SESSION_COOKIE_NAME)
    identity = resolve_session(db, token) if token else None

    if identity is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Authentication required")

    return identity


CurrentUser = Annotated[AuthenticatedUser, Depends(get_current_user)]


def require_permission(*codes: str) -> Callable[..., AuthenticatedUser]:
    """Requires every listed permission: `Depends(require_permission("content.edit"))`."""

    if not codes:
        raise ValueError("require_permission needs at least one permission code")

    def check(identity: CurrentUser) -> AuthenticatedUser:
        if not identity.permissions.issuperset(codes):
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Permission denied")
        return identity

    return check
