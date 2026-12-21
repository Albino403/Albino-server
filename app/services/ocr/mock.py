from PIL.Image import Image

from app.services.ocr.base import OcrLine


class MockOcrEngine:
    """Flutter 선행 연동용 고정 응답."""

    name = "mock"

    @property
    def ready(self) -> bool:
        return True

    def recognize(self, image: Image) -> list[OcrLine]:
        return [OcrLine(text="Welcome, adventurer!", confidence=0.97, bbox=(412, 588, 356, 38))]
