from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.body_limit import BodyLimitMiddleware
from app.core.csrf import OriginCheckMiddleware
from app.core.security_headers import SecurityHeadersMiddleware
from app.api.v1.router import api_router


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    description="Ad Club Madras Backend API",
    debug=settings.DEBUG,
    # Interactive docs are not exposed in production.
    docs_url=None if settings.APP_ENV == "production" else "/docs",
    redoc_url=None if settings.APP_ENV == "production" else "/redoc",
    openapi_url=None if settings.APP_ENV == "production" else "/openapi.json",
)


# Refuses oversized bodies before they are read
app.add_middleware(BodyLimitMiddleware, max_bytes=settings.max_request_bytes)


# CSRF protection (added before CORS so CORS stays outermost)
app.add_middleware(OriginCheckMiddleware)


# Security headers on every answer, refusals included
app.add_middleware(SecurityHeadersMiddleware)


# CORS configuration
app.add_middleware(
    CORSMiddleware,
    allow_origins=[settings.FRONTEND_ORIGIN],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Register API routes
app.include_router(
    api_router,
    prefix=settings.API_V1_PREFIX,
)


# Root endpoint
@app.get("/", tags=["Application"])
def root():
    return {
        "application": settings.APP_NAME,
        "version": settings.APP_VERSION,
        "status": "running",
    }
