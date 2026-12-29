import logging

from app.core.config import Settings
from app.services.ocr.base import OcrEngine, OcrLine, UnavailableOcrEngine
from app.services.ocr.mock import MockOcrEngine

__all__ = ["OcrEngine", "OcrLine", "create_korean_ocr_engine", "create_ocr_engine"]

logger = logging.getLogger("albino.ocr")


def create_ocr_engine(settings: Settings, rec_model: str | None = None) -> OcrEngine:
    """rec_model 을 주면 인식 모델만 바꾼다 (한국어 모델, #139)."""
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
            rec_model=rec_model or settings.ocr_rec_model,
            max_side=settings.ocr_max_side,
            textline_orientation=settings.ocr_textline_orientation,
            enable_mkldnn=settings.ocr_enable_mkldnn,
            min_scale=settings.ocr_min_scale,
            rec_batch_size=settings.ocr_rec_batch_size,
        )
    return UnavailableOcrEngine(settings.ocr_engine)


def create_korean_ocr_engine(settings: Settings) -> OcrEngine | None:
    """한국어를 읽는 OCR 엔진 (#139). 번역 언어가 한국어가 아닐 때 쓴다.

    mock 이거나 OCR_KOREAN_REC_MODEL 이 비었으면 None (기본 엔진을 쓴다).
    로드에 실패해도 서버는 뜬다 → None 을 돌려주고 기본 엔진으로 읽는다.
    """
    model = settings.ocr_korean_rec_model
    if not model or settings.mock_mode or settings.ocr_engine != "paddleocr":
        return None
    try:
        engine = create_ocr_engine(settings, rec_model=model)
    except Exception:
        logger.exception("korean OCR model failed to load (%s), using the default engine", model)
        return None
    return engine if engine.ready else None
