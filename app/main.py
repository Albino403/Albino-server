import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.concurrency import run_in_threadpool

from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.services.cache import TranslationCache
from app.services.ocr import create_ocr_engine
from app.services.rate_limit import RateLimiter
from app.services.session import SessionStore
from app.services.translation import create_translator

logger = logging.getLogger("albino")


def configure_logging() -> None:
    """albino.* 로그를 INFO 로 출력한다. uvicorn 은 자기 로거만 설정하므로 따로 붙인다."""
    if logger.handlers:
        return
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(levelname)s:     %(name)s - %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    # PaddleOCR 모델 로드는 수 초 걸리므로 스레드에서 실행
    app.state.ocr_engine = await run_in_threadpool(create_ocr_engine, settings)
    app.state.translator = create_translator(settings)
    app.state.translation_cache = TranslationCache(settings.translation_cache_size)
    app.state.session_store = SessionStore(settings.session_ttl_seconds)
    app.state.rate_limiter = RateLimiter(settings.rate_limit_per_minute)
    logger.info(
        "started (mock_mode=%s, ocr=%s, translator=%s)",
        settings.mock_mode,
        app.state.ocr_engine.name,
        app.state.translator.provider,
    )
    yield


def create_app() -> FastAPI:
    configure_logging()
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version=settings.version, lifespan=lifespan)
    register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.api_prefix)
    return app


app = create_app()
