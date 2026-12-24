from dataclasses import dataclass
from typing import Protocol

from PIL.Image import Image

from app.core.errors import AppError
from app.services.ocr.geometry import Polygon


@dataclass(frozen=True)
class OcrLine:
    """문장 단위로 묶인 인식 결과. bbox = (x, y, width, height), 원본 프레임 기준 픽셀.

    polygon: 글자를 감싸는 기운 상자 네 점 (읽는 방향 기준 왼쪽 위부터 시계 방향).
             None 이면 bbox 그대로.
    angle: 읽는 방향 기울기(도, 시계 방향 +). geometry.py 참고 (OCR-08).
    """

    text: str
    confidence: float
    bbox: tuple[int, int, int, int]
    polygon: Polygon | None = None
    angle: float = 0.0


class OcrEngine(Protocol):
    """OCR 엔진. supports_partial = True 면 바뀐 영역만 잘라 읽는다 (#111, 없으면 False)."""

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
