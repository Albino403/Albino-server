"""OCR 축소 배율 계산 (#57, #65)."""

import sys
from types import ModuleType

import pytest

from app.core.config import Settings
from app.services.ocr import create_ocr_engine
from app.services.ocr.scaling import shrink_scale


@pytest.mark.parametrize(
    ("size", "max_side", "min_scale", "expected_side"),
    [
        ((1280, 720), 640, 0.0, 640),  # 기존 동작 (#57)
        ((3840, 2160), 640, 0.0, 640),
        ((1280, 720), 640, 0.375, 640),  # 720p 는 하한(480)보다 640 이 커서 그대로
        ((1920, 1080), 640, 0.375, 720),
        ((2560, 1440), 640, 0.375, 960),
        ((3840, 2160), 640, 0.375, 1440),
        ((600, 400), 640, 0.375, 600),  # 작은 이미지는 줄이지 않는다
        ((3840, 2160), 0, 0.375, 3840),  # max_side 0 = 원본
        ((1920, 1080), 640, 2.0, 1920),  # 키우지는 않는다
    ],
)
def test_shrink_scale(size, max_side, min_scale, expected_side):
    scale = shrink_scale(size, max_side, min_scale)
    assert round(max(size) * scale) == expected_side


def test_min_scale_off_by_default_and_passed_to_paddle(monkeypatch):
    captured: dict = {}

    class FakePaddleOcrEngine:
        def __init__(self, **kwargs) -> None:
            captured.update(kwargs)

    fake = ModuleType("app.services.ocr.paddle")
    fake.PaddleOcrEngine = FakePaddleOcrEngine
    monkeypatch.setitem(sys.modules, "app.services.ocr.paddle", fake)
    monkeypatch.delenv("OCR_MIN_SCALE", raising=False)

    assert Settings(_env_file=None).ocr_min_scale == 0.0
    create_ocr_engine(
        Settings(_env_file=None, mock_mode=False, ocr_engine="paddleocr", ocr_min_scale=0.375)
    )
    assert captured["min_scale"] == 0.375
