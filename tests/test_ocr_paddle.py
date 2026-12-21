"""PaddleOcrEngine 좌표 변환 테스트 (실제 모델 없이 가짜 predictor 사용)."""

import pytest

# paddleocr(ocr 의존성 그룹)가 없는 환경(CI 등)에서는 이 파일 전체를 건너뛴다.
# numpy 도 ocr 그룹으로만 설치되므로 반드시 이 줄 다음에 import 한다.
pytest.importorskip("paddleocr")

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from app.services.ocr.paddle import PaddleOcrEngine  # noqa: E402


def box_poly(x0, y0, x1, y1):
    return np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]])


class FakePredictor:
    def __init__(self, result=None):
        self.seen_shape = None
        self.result = result or {
            "rec_texts": ["Welcome,", "adventurer!", " "],
            "rec_scores": [0.99, 0.95, 0.1],
            "rec_polys": [
                box_poly(206, 294, 262, 313),
                box_poly(266, 294, 384, 313),
                box_poly(0, 0, 1, 1),
            ],
            "textline_orientation_angles": [0, 0, 0],
        }

    def predict(self, arr):
        self.seen_shape = arr.shape
        return [self.result]


def make_engine(max_side, result=None):
    import threading

    engine = object.__new__(PaddleOcrEngine)
    engine.max_side = max_side
    engine._lock = threading.Lock()
    engine._ocr = FakePredictor(result)
    return engine


def test_downscaled_boxes_are_restored_to_original_pixels():
    engine = make_engine(max_side=640)
    lines = engine.recognize(Image.new("RGB", (1280, 720)))
    assert engine._ocr.seen_shape == (360, 640, 3)
    assert len(lines) == 1
    assert lines[0].text == "Welcome, adventurer!"
    assert lines[0].bbox == (412, 588, 356, 38)


def test_no_scaling_when_max_side_is_zero():
    engine = make_engine(max_side=0)
    engine.recognize(Image.new("RGB", (1280, 720)))
    assert engine._ocr.seen_shape == (720, 1280, 3)
