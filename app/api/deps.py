import hmac
import ipaddress
from typing import Annotated

from fastapi import Depends, Request, Security
from fastapi.security import APIKeyHeader
from starlette.requests import HTTPConnection

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.services.cache import TranslationCache
from app.services.metrics import Metrics
from app.services.ocr import OcrEngine
from app.services.ocr.gate import OcrGate
from app.services.rate_limit import RateLimiter
from app.services.session import SessionStore
from app.services.stt import SpeechRecognizer
from app.services.subtitles import SubtitleHub
from app.services.translation import Translator


# HTTPConnection: HTTP 요청과 WebSocket 모두에서 쓸 수 있다
def get_ocr_engine(request: HTTPConnection) -> OcrEngine:
    return request.app.state.ocr_engine


def get_korean_ocr_engine(request: HTTPConnection) -> OcrEngine | None:
    """한국어를 읽는 OCR 엔진 (#139). 없으면 None (기본 엔진을 쓴다)."""
    return getattr(request.app.state, "korean_ocr_engine", None)


def get_ocr_gate(request: HTTPConnection) -> OcrGate:
    return request.app.state.ocr_gate


def get_translator(request: HTTPConnection) -> Translator:
    return request.app.state.translator


def get_translation_cache(request: HTTPConnection) -> TranslationCache:
    return request.app.state.translation_cache


def get_session_store(request: HTTPConnection) -> SessionStore:
    return request.app.state.session_store


def get_speech_recognizer(request: HTTPConnection) -> SpeechRecognizer:
    return request.app.state.speech_recognizer


def get_subtitle_hub(request: HTTPConnection) -> SubtitleHub:
    return request.app.state.subtitle_hub


def get_metrics(request: HTTPConnection) -> Metrics:
    return request.app.state.metrics


def client_key(conn: HTTPConnection) -> str:
    """요청 제한·접근 검사에 쓰는 클라이언트 IP. 알 수 없으면 "unknown"."""
    return conn.client.host if conn.client else "unknown"


def enforce_rate_limit(request: Request) -> None:
    """라우터 dependencies 에 붙여 쓴다. 클라이언트 IP 기준으로 센다 (ERR-04)."""
    limiter: RateLimiter = request.app.state.rate_limiter
    limiter.check(client_key(request))


SettingsDep = Annotated[Settings, Depends(get_settings)]

APP_TOKEN_HEADER = "x-app-token"


def check_app_token(conn: HTTPConnection, settings: Settings) -> None:
    """APP_TOKEN 이 설정돼 있으면 X-App-Token 헤더가 같아야 한다 (#91). HTTP·WS 공용.

    비교는 시간 차이가 없는 hmac.compare_digest. 토큰 값은 오류 메시지에 넣지 않는다.
    """
    expected = settings.app_token.get_secret_value()
    if not expected:
        return
    given = conn.headers.get(APP_TOKEN_HEADER, "")
    if not hmac.compare_digest(given.encode(), expected.encode()):
        raise AppError(401, "UNAUTHORIZED", "missing or invalid X-App-Token header")


# Swagger(/docs) 의 Authorize 버튼에 토큰 입력칸을 보이기 위한 선언 (#100).
# auto_error=False: 헤더가 없어도 여기서 막지 않는다.
# 검사는 check_app_token 이 한다 (APP_TOKEN 이 비면 통과)
app_token_scheme = APIKeyHeader(
    name="X-App-Token",
    scheme_name="AppToken",
    description="서버에 APP_TOKEN 이 설정돼 있을 때만 필요하다 (학교 서버). 시연 Mac 은 비워 둔다.",
    auto_error=False,
)


def require_app_token(
    request: Request,
    settings: SettingsDep,
    _token: Annotated[str | None, Security(app_token_scheme)] = None,
) -> None:
    """라우터 dependencies 에 붙여 쓴다. 요청 제한 뒤에 둬서 토큰 추측도 횟수 제한을 받게 한다."""
    check_app_token(request, settings)


def is_local(host: str | None) -> bool:
    """이 PC(루프백)에서 온 요청인지."""
    try:
        ip = ipaddress.ip_address(host or "")
    except ValueError:
        return host == "localhost"
    mapped = getattr(ip, "ipv4_mapped", None)  # ::ffff:127.0.0.1
    return ip.is_loopback or (mapped is not None and mapped.is_loopback)


PROXY_HEADERS = ("x-forwarded-for", "forwarded", "cf-connecting-ip", "x-real-ip")


def require_overlay_access(request: Request, settings: SettingsDep) -> None:
    """자막 페이지·이벤트는 기본으로 이 PC 에서만 연다 (#51). OVERLAY_ALLOW_REMOTE=true 면 허용."""
    if settings.overlay_allow_remote:
        return
    # 터널·프록시(cloudflared 등)를 거친 요청은 루프백에서 온 것처럼 보이므로 다른 PC 로 본다
    proxied = any(h in request.headers for h in PROXY_HEADERS)
    if not proxied and is_local(client_key(request)):
        return
    raise AppError(
        403,
        "FORBIDDEN",
        "subtitle pages are only available on this PC (set OVERLAY_ALLOW_REMOTE=true to allow)",
    )


def require_read_page(settings: SettingsDep) -> None:
    """낭독 페이지(#52)는 범위 밖 선택 기능이라 ENABLE_READ_PAGE=true 일 때만 연다 (#66)."""
    if not settings.enable_read_page:
        raise AppError(404, "NOT_FOUND", "read page is disabled (set ENABLE_READ_PAGE=true)")


def is_private_network(host: str | None) -> bool:
    """이 PC 또는 사설 네트워크(공유기 내부망, Docker 네트워크)에서 온 요청인지."""
    if is_local(host):
        return True
    try:
        ip = ipaddress.ip_address(host or "")
    except ValueError:
        return False
    mapped = getattr(ip, "ipv4_mapped", None)
    return (mapped or ip).is_private


def require_metrics_access(request: Request, settings: SettingsDep) -> None:
    """/metrics (#79) 는 ENABLE_METRICS=true 일 때만, 이 PC·사설 네트워크에서만 연다.

    Docker 안의 Prometheus 는 루프백이 아니라 Docker 네트워크 주소로 들어오므로
    사설 주소를 허용한다.
    터널·프록시를 거친 요청은 바깥에서 온 것으로 보고 막는다.
    """
    if not settings.enable_metrics:
        raise AppError(404, "NOT_FOUND", "metrics are disabled (set ENABLE_METRICS=true)")
    proxied = any(h in request.headers for h in PROXY_HEADERS)
    if proxied or not is_private_network(client_key(request)):
        raise AppError(403, "FORBIDDEN", "metrics are only available on the local network")


SessionDep = Annotated[SessionStore, Depends(get_session_store)]
OcrDep = Annotated[OcrEngine, Depends(get_ocr_engine)]
KoreanOcrDep = Annotated[OcrEngine | None, Depends(get_korean_ocr_engine)]
OcrGateDep = Annotated[OcrGate, Depends(get_ocr_gate)]
TranslatorDep = Annotated[Translator, Depends(get_translator)]
CacheDep = Annotated[TranslationCache, Depends(get_translation_cache)]
SttDep = Annotated[SpeechRecognizer, Depends(get_speech_recognizer)]
SubtitleDep = Annotated[SubtitleHub, Depends(get_subtitle_hub)]
MetricsDep = Annotated[Metrics, Depends(get_metrics)]
