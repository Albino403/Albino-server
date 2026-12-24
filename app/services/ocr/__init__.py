import logging

from app.core.config import Settings
from app.services.ocr.base import OcrEngine, OcrLine, UnavailableOcrEngine
from app.services.ocr.mock import MockOcrEngine

__all__ = ["OcrEngine", "OcrLine", "create_ocr_engine"]

logger = logging.getLogger("albino.ocr")


def create_ocr_engine(settings: Settings) -> OcrEngine:
    if settings.mock_mode or settings.ocr_engine == "mock":
        return MockOcrEngine()
    if settings.ocr_engine == "paddleocr":
        try:
            from app.services.ocr.paddle import PaddleOcrEngine
        except ImportError:
            logger.error("paddleocr 가 설치되지 않았습니다: uv sync --group ocr")
            return UnavailableOcrEngine(settings.ocr_engine)
        return PaddleOcrEngine(
            det_model=settings.ocr_det_model,
            rec_model=settings.ocr_rec_model,
            max_side=settings.ocr_max_side,
            textline_orientation=settings.ocr_textline_orientation,
            enable_mkldnn=settings.ocr_enable_mkldnn,
            min_scale=settings.ocr_min_scale,
            rec_batch_size=settings.ocr_rec_batch_size,
        )
    return UnavailableOcrEngine(settings.ocr_engine)
