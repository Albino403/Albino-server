"""음성 인식(STT) 엔진 인터페이스 (STT-02~04). Whisper 로컬, 스트리밍 API, Mock 을 바꿔 끼운다."""

from typing import Protocol

from app.core.errors import AppError


class SpeechRecognizer(Protocol):
    name: str

    @property
    def ready(self) -> bool: ...

    def transcribe(self, pcm: bytes, sample_rate: int, language: str) -> str:
        """16-bit little-endian mono PCM 한 덩어리를 글자로.

        무거운 동기 작업이라 threadpool 에서 부른다.
        """
        ...


class UnavailableSpeechRecognizer:
    """엔진이 설치·로드되지 않았을 때. 호출하면 503."""

    def __init__(self, name: str) -> None:
        self.name = name

    @property
    def ready(self) -> bool:
        return False

    def transcribe(self, pcm: bytes, sample_rate: int, language: str) -> str:
        raise AppError(503, "STT_UNAVAILABLE", f"STT engine '{self.name}' is not available")
