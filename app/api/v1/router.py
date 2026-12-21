from fastapi import APIRouter

from app.api.v1.health import router as health_router
from app.modules.admin.router import router as admin_router
from app.modules.auth.router import router as auth_router
from app.modules.content.router import public_router as content_router
from app.modules.enquiries.router import public_router as enquiries_router
from app.modules.media.router import public_router as media_router
from app.modules.users.router import password_router


api_router = APIRouter()


api_router.include_router(health_router)
api_router.include_router(auth_router)
api_router.include_router(password_router)
api_router.include_router(admin_router)
api_router.include_router(media_router)
api_router.include_router(content_router)
api_router.include_router(enquiries_router)
