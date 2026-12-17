from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import settings


SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


class OriginCheckMiddleware:
    """Rejects cross-site writes.

    Browsers send `Origin` on every unsafe request, so a present value must be
    the site's own origin. A missing value is accepted only when no session
    cookie is attached (nothing to forge).
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:

        if scope["type"] == "http" and scope["method"] not in SAFE_METHODS:
            headers = Headers(scope=scope)
            origin = headers.get("origin")
            has_session = f"{settings.SESSION_COOKIE_NAME}=" in headers.get("cookie", "")

            if origin != settings.FRONTEND_ORIGIN and (origin is not None or has_session):
                response = JSONResponse({"detail": "Request origin not allowed"}, status_code=403)
                await response(scope, receive, send)
                return

        await self.app(scope, receive, send)
