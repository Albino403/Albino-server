import logging

from app.core.config import Settings
from app.services.stt.base import SpeechRecognizer, UnavailableSpeechRecognizer
from app.services.stt.mock import MockSpeechRecognizer

__all__ = ["SpeechRecognizer", "create_speech_recognizer"]

logger = logging.getLogger("albino.stt")


def create_speech_recognizer(settings: Settings) -> SpeechRecognizer:
    """STT_ENGINE 으로 고른다. 설치·로드에 실패해도 서버는 뜨고 ready=False (503)."""
    if settings.mock_mode or settings.stt_engine == "mock":
        return MockSpeechRecognizer()
    if settings.stt_engine == "whisper":
        try:
            from app.services.stt.whisper import WhisperRecognizer
        except ImportError:
            logger.warning("faster-whisper 가 설치되지 않았습니다: uv sync --group stt")
            return UnavailableSpeechRecognizer(settings.stt_engine)
        try:
            return WhisperRecognizer(settings.stt_model)
        except Exception as exc:  # noqa: BLE001 - 모델 로드 실패로 서버 시작이 죽으면 안 된다
            logger.error("whisper 모델 로드 실패: %s", type(exc).__name__)
            return UnavailableSpeechRecognizer(settings.stt_engine)
    logger.warning("unknown STT_ENGINE: %s", settings.stt_engine)
    return UnavailableSpeechRecognizer(settings.stt_engine)
