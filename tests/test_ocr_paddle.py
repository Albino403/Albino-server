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


def make_engine(max_side, result=None, min_scale=0.0):
    import threading

    engine = object.__new__(PaddleOcrEngine)
    engine.max_side = max_side
    engine.min_scale = min_scale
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


def test_rotated_and_flipped_lines_get_polygon_and_angle():
    result = {
        "rec_texts": ["ITEM SHOP OPEN", "EXIT"],
        "rec_scores": [0.98, 0.9],
        "rec_polys": [
            np.array([[413, 399], [748, 310], [757, 345], [422, 434]]),  # 반시계 15도
            np.array([[561, 567], [913, 570], [913, 616], [561, 613]]),  # 뒤집힘
        ],
        "textline_orientation_angles": [0, 1],
    }
    engine = make_engine(max_side=0, result=result)
    tilted, flipped = engine.recognize(Image.new("RGB", (1280, 720)))
    assert tilted.text == "ITEM SHOP OPEN"
    assert tilted.angle == pytest.approx(-14.9, abs=0.2)
    assert tilted.bbox == (413, 310, 344, 124)
    assert flipped.angle == pytest.approx(-179.5, abs=0.2)
    # 뒤집힌 글자의 첫 점은 읽는 방향 기준 왼쪽 위 = 이미지의 오른쪽 아래 근처
    assert flipped.polygon[0][0] > 900 and flipped.polygon[0][1] > 600


def test_orientation_off_values_are_ignored():
    result = {
        "rec_texts": ["Hi"],
        "rec_scores": [0.9],
        "rec_polys": [box_poly(10, 10, 60, 30)],
        "textline_orientation_angles": [-1],  # 방향 판별을 끄면 -1
    }
    [ln] = make_engine(max_side=0, result=result).recognize(Image.new("RGB", (100, 100)))
    assert ln.angle == 0
    assert ln.polygon == ((10, 10), (60, 10), (60, 30), (10, 30))


def test_downscaled_polygon_is_restored():
    result = {
        "rec_texts": ["Hi"],
        "rec_scores": [0.9],
        "rec_polys": [box_poly(10, 10, 60, 30)],
        "textline_orientation_angles": [0],
    }
    [ln] = make_engine(max_side=640, result=result).recognize(Image.new("RGB", (1280, 720)))
    assert ln.polygon == ((20, 20), (120, 20), (120, 60), (20, 60))
