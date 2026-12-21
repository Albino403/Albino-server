from app.core.config import Settings
from app.services.ocr.base import OcrEngine, OcrLine, UnavailableOcrEngine
from app.services.ocr.mock import MockOcrEngine

__all__ = ["OcrEngine", "OcrLine", "create_ocr_engine"]


def create_ocr_engine(settings: Settings) -> OcrEngine:
    if settings.mock_mode:
        return MockOcrEngine()
    # TODO(OCR PoC): settings.ocr_engine == "paddleocr" 이면 PaddleOcrEngine 반환
    return UnavailableOcrEngine(settings.ocr_engine)
