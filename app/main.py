import asyncio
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
from app.services.stt import create_speech_recognizer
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


async def check_translator(translator: object) -> None:
    """실제 번역기면 키를 한 번 확인한다. 네트워크가 안 돼도 서버 시작은 막지 않는다."""
    check = getattr(translator, "check", None)
    if check is None:
        return
    try:
        await asyncio.wait_for(check(), timeout=5)
    except Exception as exc:  # noqa: BLE001 - 확인 실패는 로그만 남기고 계속
        logger.warning("translator check skipped: %s", type(exc).__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    # PaddleOCR 모델 로드는 수 초 걸리므로 스레드에서 실행
    app.state.ocr_engine = await run_in_threadpool(create_ocr_engine, settings)
    app.state.translator = create_translator(settings)
    # Whisper 모델 로드도 수 초 걸린다
    app.state.speech_recognizer = await run_in_threadpool(create_speech_recognizer, settings)
    await check_translator(app.state.translator)
    app.state.translation_cache = TranslationCache(settings.translation_cache_size)
    app.state.session_store = SessionStore(settings.session_ttl_seconds)
    app.state.rate_limiter = RateLimiter(settings.rate_limit_per_minute)
    logger.info(
        "started (mock_mode=%s, ocr=%s, translator=%s, stt=%s)",
        settings.mock_mode,
        app.state.ocr_engine.name,
        app.state.translator.provider,
        app.state.speech_recognizer.name,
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
