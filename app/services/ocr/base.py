from dataclasses import dataclass
from typing import Protocol

from PIL.Image import Image

from app.core.errors import AppError


@dataclass(frozen=True)
class OcrLine:
    """문장 단위로 묶인 인식 결과. bbox = (x, y, width, height), 원본 프레임 기준 픽셀."""

    text: str
    confidence: float
    bbox: tuple[int, int, int, int]


class OcrEngine(Protocol):
    name: str

    @property
    def ready(self) -> bool: ...

    def recognize(self, image: Image) -> list[OcrLine]: ...


class UnavailableOcrEngine:
    """실제 엔진이 아직 연결되지 않았을 때 사용. 호출하면 503."""

    def __init__(self, name: str) -> None:
        self.name = name

    @property
    def ready(self) -> bool:
        return False

    def recognize(self, image: Image) -> list[OcrLine]:
        raise AppError(503, "OCR_UNAVAILABLE", f"OCR engine '{self.name}' is not available")
