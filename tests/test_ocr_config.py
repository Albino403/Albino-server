"""OCR 설정 기본값과 팩토리 연결 (#57, #71, #106)."""

import sys
from types import ModuleType

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.services.ocr import create_ocr_engine


def test_default_max_side_is_1280(monkeypatch):
    """실제 스크린샷에서 게임 메뉴의 작은 글자를 읽으려고 1280 으로 올렸다 (#7)."""
    monkeypatch.delenv("OCR_MAX_SIDE", raising=False)
    assert Settings(_env_file=None).ocr_max_side == 1280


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
    assert captured["max_side"] == 1280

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


def test_rec_batch_size_defaults_to_one_and_is_passed_to_paddle(monkeypatch):
    """인식 배치 1 이 PaddleOCR 기본 6 보다 2배 이상 빠르다 (#106). 설정값이 엔진까지 가는지."""
    captured: dict = {}

    class FakePaddleOcrEngine:
        def __init__(self, **kwargs) -> None:
            captured.update(kwargs)

    fake = ModuleType("app.services.ocr.paddle")
    fake.PaddleOcrEngine = FakePaddleOcrEngine
    monkeypatch.setitem(sys.modules, "app.services.ocr.paddle", fake)
    monkeypatch.delenv("OCR_REC_BATCH_SIZE", raising=False)

    assert Settings(_env_file=None).ocr_rec_batch_size == 1
    create_ocr_engine(Settings(_env_file=None, mock_mode=False, ocr_engine="paddleocr"))
    assert captured["rec_batch_size"] == 1

    create_ocr_engine(
        Settings(_env_file=None, mock_mode=False, ocr_engine="paddleocr", ocr_rec_batch_size=6)
    )
    assert captured["rec_batch_size"] == 6


def test_rec_batch_size_must_be_positive(monkeypatch):
    monkeypatch.setenv("OCR_REC_BATCH_SIZE", "0")
    with pytest.raises(ValidationError):
        Settings(_env_file=None)
