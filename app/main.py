import asyncio
import contextlib
import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from starlette.formparsers import MultiPartParser

from app.api import metrics, pages
from app.api.openapi_docs import DESCRIPTION, TAGS
from app.api.v1.router import api_router
from app.core.config import APP_CLIENT_TIMEOUT_SECONDS, Settings, get_settings
from app.core.errors import error_body, register_exception_handlers
from app.services.activity import ActivityReporter, RequestActivity, report_activity
from app.services.cache import TranslationCache
from app.services.metrics import UNMATCHED_ROUTE, Metrics
from app.services.ocr import create_korean_ocr_engine, create_ocr_engine
from app.services.ocr.gate import OcrGate
from app.services.rate_limit import RateLimiter
from app.services.session import SessionStore
from app.services.stt import create_speech_recognizer
from app.services.subtitles import SubtitleHub
from app.services.translation import create_translator
from app.services.translation.keepalive import keep_translator_alive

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


def time_budget_warning(settings: Settings) -> str | None:
    """OCR 제한 + 번역 상한이 앱 한도를 넘으면 경고 문구 (#106).

    넘으면 느린 화면은 서버가 끝까지 처리해도 앱이 먼저 포기해 결과가 닿지 못한다.
    """
    budget = settings.ocr_timeout_seconds + settings.translation_deadline_seconds
    if budget <= APP_CLIENT_TIMEOUT_SECONDS:
        return None
    return (
        f"OCR_TIMEOUT_SECONDS({settings.ocr_timeout_seconds:g}) + "
        f"TRANSLATION_DEADLINE_SECONDS({settings.translation_deadline_seconds:g}) = {budget:g}s "
        f"exceeds the app timeout ({APP_CLIENT_TIMEOUT_SECONDS:g}s): "
        "slow frames will be dropped by the app"
    )


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    if warning := time_budget_warning(settings):
        logger.warning(warning)
    # PaddleOCR 모델 로드는 수 초 걸리므로 스레드에서 실행
    app.state.ocr_engine = await run_in_threadpool(create_ocr_engine, settings)
    # 번역 언어가 일본어일 때 한글을 읽는 엔진 (#139). 끄거나 실패하면 None
    app.state.korean_ocr_engine = await run_in_threadpool(create_korean_ocr_engine, settings)
    # OCR 은 한 번에 하나만 (#106). 테스트가 엔진을 바꿔 끼워도 차례 관리는 그대로다
    app.state.ocr_gate = OcrGate()
    app.state.translator = create_translator(settings)
    # Whisper 모델 로드도 수 초 걸린다
    app.state.speech_recognizer = await run_in_threadpool(create_speech_recognizer, settings)
    await check_translator(app.state.translator)
    app.state.translation_cache = TranslationCache(settings.translation_cache_size)
    app.state.session_store = SessionStore(settings.session_ttl_seconds)
    app.state.rate_limiter = RateLimiter(settings.rate_limit_per_minute)
    app.state.subtitle_hub = SubtitleHub(ttl_seconds=settings.session_ttl_seconds)
    logger.info(
        "started (mock_mode=%s, ocr=%s, korean_ocr=%s, translator=%s, stt=%s)",
        settings.mock_mode,
        app.state.ocr_engine.name,
        "on" if app.state.korean_ocr_engine else "off",
        app.state.translator.provider,
        app.state.speech_recognizer.name,
    )
    # 번역기 연결 유지 (#121). 서버를 끌 때 취소한다
    keepalive = asyncio.create_task(
        keep_translator_alive(app.state.translator, settings.translator_keepalive_seconds)
    )
    # 요청이 들어오는지 로그로 (#127)
    activity = asyncio.create_task(
        report_activity(ActivityReporter(app.state.activity, settings.activity_log_seconds))
    )
    try:
        yield
    finally:
        for task in (keepalive, activity):
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task


def full_path(request: Request, template: str) -> str:
    """/api/v1 아래 경로 템플릿은 앞부분(/api/v1)이 빠져 있어 실제 주소처럼 붙인다 (#127)."""
    prefix = get_settings().api_prefix
    if request.url.path.startswith(prefix + "/") and not template.startswith(prefix):
        return prefix + template
    return template


def keep_uploads_in_memory(max_bytes: int) -> None:
    """업로드 이미지가 디스크 임시 파일로 넘어가지 않게 한다 (NFR-06).

    Starlette 는 업로드 파일을 1MB 까지만 메모리에 두고 넘으면 임시 파일(디스크)로 옮긴다.
    실제 1280x720 PNG 스크린샷은 1~2MB 가 흔해서, 업로드 한도(MAX_IMAGE_BYTES)보다 크게 올린다.
    한도를 넘는 업로드는 read_upload 가 413 으로 거절한다.
    """
    needed = max_bytes + 1024 * 1024  # 한도 + 여유 1MB
    if MultiPartParser.spool_max_size < needed:
        MultiPartParser.spool_max_size = needed


def create_app() -> FastAPI:
    configure_logging()
    settings = get_settings()
    keep_uploads_in_memory(settings.max_image_bytes)
    app = FastAPI(
        title=settings.app_name,
        version=settings.version,
        description=DESCRIPTION,
        openapi_tags=TAGS,
        lifespan=lifespan,
    )
    # 요청 기록은 lifespan 전에도 쓰일 수 있어 앱을 만들 때 둔다 (#79)
    app.state.metrics = Metrics()
    app.state.activity = RequestActivity()
    register_exception_handlers(app)
    body_limit = settings.max_image_bytes + 1024 * 1024

    @app.middleware("http")
    async def reject_oversized_body(request: Request, call_next):
        """본문을 읽기 전에 Content-Length 로 너무 큰 요청을 거절한다 (NFR-06).

        읽기 시작하면 Starlette 가 큰 업로드를 디스크 임시 파일로 옮기므로, 그 전에 막는다.
        """
        length = request.headers.get("content-length")
        if length and length.isdigit() and int(length) > body_limit:
            return JSONResponse(
                status_code=413,
                content=error_body("PAYLOAD_TOO_LARGE", f"request body exceeds {body_limit} bytes"),
            )
        return await call_next(request)

    @app.middleware("http")
    async def record_metrics(request: Request, call_next):
        """요청 수·처리 시간을 경로 템플릿 단위로 센다 (#79).

        세션 ID 같은 값은 라벨에 넣지 않는다.
        """
        start = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            route = request.scope.get("route")
            path = getattr(route, "path", UNMATCHED_ROUTE)
            app.state.metrics.observe_request(
                request.method, path, status, time.perf_counter() - start
            )
            # 요청 활동 로그 (#127). Prometheus 수집(/metrics)은 앱 요청이 아니라 뺀다.
            # 경로는 템플릿이라 세션 ID·읽기 토큰이 남지 않는다
            if path != "/metrics":
                host = request.client.host if request.client else "unknown"
                app.state.activity.record(host, request.method, full_path(request, path), status)

    app.include_router(api_router, prefix=settings.api_prefix)
    # 자막·낭독 화면은 사람이 주소창에 치는 주소라 /api/v1 밖에 둔다
    app.include_router(pages.router)
    app.include_router(metrics.router)
    return app


app = create_app()
