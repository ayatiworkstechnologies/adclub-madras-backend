from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError

from app.core.config import settings
from app.core.security import password_problem
from app.modules.auth.dependencies import CurrentUser, DbSession, require_permission
from app.modules.auth.service import TooManyAttempts
from app.modules.roles.permissions import PermissionCode
from app.modules.users import service
from app.modules.users.model import User
from app.modules.users.schemas import (
    ChangePassword,
    PasswordLinkResponse,
    SetPassword,
    UserCreate,
    UserCreated,
    UserItem,
    UserPage,
    UserUpdate,
)


def no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


# Mounted on the admin router, which already requires `admin.access`.
router = APIRouter(
    prefix="/users", dependencies=[Depends(require_permission(PermissionCode.USERS_VIEW)), Depends(no_store)]
)
managers_only = [Depends(require_permission(PermissionCode.USERS_MANAGE))]

# For the owner of an account: no CMS permission needed.
password_router = APIRouter(prefix="/auth", tags=["Authentication"], dependencies=[Depends(no_store)])


def get_user(user_id: int, db: DbSession) -> User:
    user = service.find_user(db, user_id)
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="There is no such account")
    return user


Found = Annotated[User, Depends(get_user)]


def _refusal(error: service.Refused) -> HTTPException:
    code = status.HTTP_403_FORBIDDEN if isinstance(error, service.NotAllowed) else status.HTTP_409_CONFLICT
    return HTTPException(code, detail=str(error))


@router.get("")
def list_users(
    db: DbSession,
    page: Annotated[int, Query(ge=1, le=100_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    search: Annotated[str, Query(max_length=100)] = "",
    role: Annotated[str | None, Query(max_length=100)] = None,
    is_active: bool | None = None,
) -> UserPage:
    return service.list_users(db, page, page_size, search, role, is_active)


@router.post("", status_code=status.HTTP_201_CREATED, dependencies=managers_only)
def create_user(new: UserCreate, identity: CurrentUser, db: DbSession) -> UserCreated:
    try:
        user, link = service.create_user(db, identity, new)
    except service.Refused as error:
        raise _refusal(error) from None
    return UserCreated(user=user, password_link=link)


@router.patch("/{user_id}", dependencies=managers_only)
def update_user(user: Found, update: UserUpdate, identity: CurrentUser, db: DbSession) -> UserItem:
    try:
        return service.update_user(db, identity, user.id, update)
    except service.Refused as error:
        raise _refusal(error) from None


@router.post("/{user_id}/password-link", dependencies=managers_only)
def create_password_link(user: Found, identity: CurrentUser, db: DbSession) -> PasswordLinkResponse:
    """A one-time link with which the account's owner chooses a new password."""
    try:
        return service.create_password_link(db, identity, user.id)
    except service.Refused as error:
        raise _refusal(error) from None


@router.post("/{user_id}/end-sessions", dependencies=managers_only)
def end_sessions(user: Found, identity: CurrentUser, db: DbSession) -> UserItem:
    try:
        return service.end_sessions(db, identity, user.id)
    except service.Refused as error:
        raise _refusal(error) from None


def _check(password: str) -> None:
    if problem := password_problem(password):
        # Without the input: an answer never repeats a password.
        raise RequestValidationError([{"type": "password", "loc": ("body", "password"), "msg": problem, "input": None}])


@password_router.post("/set-password", status_code=status.HTTP_204_NO_CONTENT)
def set_password(change: SetPassword, db: DbSession) -> None:
    _check(change.password)
    try:
        service.set_password(db, change.token, change.password)
    except service.LinkInvalid:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="This link has expired or was already used. Ask a Super Admin for a new one.",
        ) from None


@password_router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(change: ChangePassword, identity: CurrentUser, request: Request, db: DbSession) -> None:
    _check(change.password)
    try:
        service.change_password(
            db, identity, change.current_password, change.password, request.client.host if request.client else None
        )
    except service.WrongPassword:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Your current password is not correct.") from None
    except TooManyAttempts:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many attempts. Please try again later.",
            headers={"Retry-After": str(settings.LOGIN_WINDOW_MINUTES * 60)},
        ) from None
