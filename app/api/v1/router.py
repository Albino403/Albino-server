from fastapi import APIRouter, Depends

from app.api.deps import enforce_rate_limit
from app.api.v1 import health, ocr, screen_translations, sessions, translations

api_router = APIRouter()
# 상태 확인은 제한하지 않는다
api_router.include_router(health.router)

limited = [Depends(enforce_rate_limit)]
api_router.include_router(ocr.router, dependencies=limited)
api_router.include_router(translations.router, dependencies=limited)
api_router.include_router(screen_translations.router, dependencies=limited)
api_router.include_router(sessions.router, dependencies=limited)
