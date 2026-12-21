from fastapi import APIRouter

from app.api.v1 import health, ocr, screen_translations, sessions, translations

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(ocr.router)
api_router.include_router(translations.router)
api_router.include_router(screen_translations.router)
api_router.include_router(sessions.router)
