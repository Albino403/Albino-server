from typing import Annotated

from fastapi import Depends, Request
from starlette.requests import HTTPConnection

from app.core.config import Settings, get_settings
from app.services.cache import TranslationCache
from app.services.ocr import OcrEngine
from app.services.rate_limit import RateLimiter
from app.services.session import SessionStore
from app.services.stt import SpeechRecognizer
from app.services.subtitles import SubtitleHub
from app.services.translation import Translator


# HTTPConnection: HTTP 요청과 WebSocket 모두에서 쓸 수 있다
def get_ocr_engine(request: HTTPConnection) -> OcrEngine:
    return request.app.state.ocr_engine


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


def enforce_rate_limit(request: Request) -> None:
    """라우터 dependencies 에 붙여 쓴다. 클라이언트 IP 기준으로 센다 (ERR-04)."""
    limiter: RateLimiter = request.app.state.rate_limiter
    limiter.check(request.client.host if request.client else "unknown")


SettingsDep = Annotated[Settings, Depends(get_settings)]
SessionDep = Annotated[SessionStore, Depends(get_session_store)]
OcrDep = Annotated[OcrEngine, Depends(get_ocr_engine)]
TranslatorDep = Annotated[Translator, Depends(get_translator)]
CacheDep = Annotated[TranslationCache, Depends(get_translation_cache)]
SttDep = Annotated[SpeechRecognizer, Depends(get_speech_recognizer)]
SubtitleDep = Annotated[SubtitleHub, Depends(get_subtitle_hub)]
