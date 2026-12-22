"""OCR 설정 기본값과 팩토리 연결 (#57, #71)."""

import sys
from types import ModuleType

from app.core.config import Settings
from app.services.ocr import create_ocr_engine


def test_default_max_side_is_640(monkeypatch):
    monkeypatch.delenv("OCR_MAX_SIDE", raising=False)
    assert Settings(_env_file=None).ocr_max_side == 640


def test_factory_passes_max_side_to_paddle(monkeypatch):
    """PaddleOCR 없이도 팩토리가 설정값을 엔진에 넘기는지 본다 (가짜 모듈)."""
    captured: dict = {}

    class FakePaddleOcrEngine:
        def __init__(self, **kwargs) -> None:
            captured.update(kwargs)

    fake = ModuleType("app.services.ocr.paddle")
    fake.PaddleOcrEngine = FakePaddleOcrEngine
    monkeypatch.setitem(sys.modules, "app.services.ocr.paddle", fake)
    monkeypatch.delenv("OCR_MAX_SIDE", raising=False)

    create_ocr_engine(Settings(_env_file=None, mock_mode=False, ocr_engine="paddleocr"))
    assert captured["max_side"] == 640

    create_ocr_engine(
        Settings(_env_file=None, mock_mode=False, ocr_engine="paddleocr", ocr_max_side=0)
    )
    assert captured["max_side"] == 0  # 0 이면 원본 크기


def test_mkldnn_off_by_default_and_passed_to_paddle(monkeypatch):
    """x86 CPU 에서 oneDNN 추론이 실패해서 기본은 끈다 (#71). 설정값이 엔진까지 가는지."""
    captured: dict = {}

    class FakePaddleOcrEngine:
        def __init__(self, **kwargs) -> None:
            captured.update(kwargs)

    fake = ModuleType("app.services.ocr.paddle")
    fake.PaddleOcrEngine = FakePaddleOcrEngine
    monkeypatch.setitem(sys.modules, "app.services.ocr.paddle", fake)
    monkeypatch.delenv("OCR_ENABLE_MKLDNN", raising=False)

    assert Settings(_env_file=None).ocr_enable_mkldnn is False
    create_ocr_engine(Settings(_env_file=None, mock_mode=False, ocr_engine="paddleocr"))
    assert captured["enable_mkldnn"] is False

    create_ocr_engine(
        Settings(_env_file=None, mock_mode=False, ocr_engine="paddleocr", ocr_enable_mkldnn=True)
    )
    assert captured["enable_mkldnn"] is True
