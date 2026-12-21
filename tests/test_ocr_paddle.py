"""PaddleOcrEngine 좌표 변환 테스트 (실제 모델 없이 가짜 predictor 사용)."""

import numpy as np
import pytest
from PIL import Image

pytest.importorskip("paddleocr")

from app.services.ocr.paddle import PaddleOcrEngine  # noqa: E402


class FakePredictor:
    def __init__(self):
        self.seen_shape = None

    def predict(self, arr):
        self.seen_shape = arr.shape
        return [
            {
                "rec_texts": ["Welcome,", "adventurer!", " "],
                "rec_scores": [0.99, 0.95, 0.1],
                "rec_boxes": np.array([[206, 294, 262, 313], [266, 294, 384, 313], [0, 0, 1, 1]]),
            }
        ]


def make_engine(max_side):
    import threading

    engine = object.__new__(PaddleOcrEngine)
    engine.max_side = max_side
    engine._lock = threading.Lock()
    engine._ocr = FakePredictor()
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
