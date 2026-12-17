from fastapi import APIRouter, HTTPException, Request, Response, status

from app.core.config import settings
from app.modules.auth import service
from app.modules.auth.dependencies import CurrentUser, DbSession
from app.modules.auth.schemas import CurrentUserResponse, LoginRequest


router = APIRouter(
    prefix="/auth",
    tags=["Authentication"],
)


def _to_response(identity: service.AuthenticatedUser) -> CurrentUserResponse:
    return CurrentUserResponse(
        id=identity.user.id,
        full_name=identity.user.full_name,
        email=identity.user.email,
        roles=sorted(identity.roles),
        permissions=sorted(identity.permissions),
    )


@router.post("/login")
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: DbSession,
) -> CurrentUserResponse:

    try:
        token, identity = service.login(
            db,
            email=payload.email,
            password=payload.password,
            ip=request.client.host if request.client else None,
            user_agent=request.headers.get("user-agent"),
            previous_token=request.cookies.get(settings.SESSION_COOKIE_NAME),
        )
    except service.InvalidCredentials:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    except service.TooManyAttempts:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Please try again later.",
            headers={"Retry-After": str(settings.LOGIN_WINDOW_MINUTES * 60)},
        )

    response.set_cookie(
        key=settings.SESSION_COOKIE_NAME,
        value=token,
        max_age=settings.SESSION_TTL_MINUTES * 60,
        path="/",
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
    )
    response.headers["Cache-Control"] = "no-store"
    return _to_response(identity)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(request: Request, response: Response, db: DbSession) -> None:
    """Idempotent: always clears the cookie, and revokes the session if there is one."""

    token = request.cookies.get(settings.SESSION_COOKIE_NAME)
    if token:
        service.logout(db, token)

    response.delete_cookie(
        key=settings.SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
    )


@router.get("/me")
def me(identity: CurrentUser, response: Response) -> CurrentUserResponse:
    response.headers["Cache-Control"] = "no-store"
    return _to_response(identity)
