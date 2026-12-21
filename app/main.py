import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.services.cache import TranslationCache
from app.services.ocr import create_ocr_engine
from app.services.translation import create_translator

logger = logging.getLogger("albino")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    app.state.ocr_engine = create_ocr_engine(settings)
    app.state.translator = create_translator(settings)
    app.state.translation_cache = TranslationCache(settings.translation_cache_size)
    logger.info(
        "started (mock_mode=%s, ocr=%s, translator=%s)",
        settings.mock_mode,
        app.state.ocr_engine.name,
        app.state.translator.provider,
    )
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version=settings.version, lifespan=lifespan)
    register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.api_prefix)
    return app


app = create_app()
