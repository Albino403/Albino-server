"""기울어진 글자 상자 계산·문장 묶기 (#17, OCR-08). PaddleOCR 없이 돈다."""

import math

import pytest

from app.services.ocr.base import OcrLine
from app.services.ocr.geometry import (
    bbox_polygon,
    merge_polygons,
    normalize_angle,
    polygon_angle,
    polygon_bbox,
)
from app.services.ocr.grouping import group_lines


def rotated_rect(cx, cy, w, h, angle):
    """중심·크기·각도(시계 방향 +)로 기운 사각형 네 점 (왼쪽 위부터 시계 방향)."""
    rad = math.radians(angle)
    cos, sin = math.cos(rad), math.sin(rad)
    corners = [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]
    return tuple((round(cx + x * cos - y * sin), round(cy + x * sin + y * cos)) for x, y in corners)


@pytest.mark.parametrize(
    ("deg", "expected"), [(0, 0), (180, 180), (-180, 180), (190, -170), (-370, -10), (725, 5)]
)
def test_normalize_angle(deg, expected):
    assert normalize_angle(deg) == expected


def test_upright_box_is_zero():
    assert polygon_angle(bbox_polygon((10, 10, 200, 40))) == 0


def test_tilted_box():
    # 실제 PaddleOCR 결과: 반시계로 15도 기운 "ITEM SHOP OPEN"
    poly = ((413, 399), (748, 310), (757, 345), (422, 434))
    assert polygon_angle(poly) == pytest.approx(-14.9, abs=0.2)


def test_flipped_box_adds_180():
    # 실제 결과: 뒤집힌 글자는 똑바른 상자 + 방향 판별 1
    poly = ((561, 267), (913, 270), (913, 316), (561, 313))
    assert polygon_angle(poly, flipped=True) == pytest.approx(-179.5, abs=0.2)


def test_vertical_box_uses_long_side():
    poly = ((418, 412), (459, 412), (457, 720), (416, 720))  # 세로로 긴 상자
    assert polygon_angle(poly) == pytest.approx(90.4, abs=0.2)  # 위 → 아래로 읽음
    assert polygon_angle(poly, flipped=True) == pytest.approx(-89.6, abs=0.2)  # 아래 → 위


def test_merge_polygons_upright():
    a, b = bbox_polygon((10, 10, 50, 20)), bbox_polygon((70, 12, 40, 20))
    assert merge_polygons([a, b], 0) == ((10, 10), (110, 10), (110, 32), (10, 32))


def test_merge_polygons_tilted_keeps_angle_and_order():
    a = rotated_rect(100, 100, 80, 20, -20)
    b = rotated_rect(190, 67, 80, 20, -20)  # 같은 줄 오른쪽 단어
    merged = merge_polygons([a, b], -20)
    assert polygon_angle(merged) == pytest.approx(-20, abs=1)
    # 왼쪽 위(읽는 방향 기준)부터 시계 방향: 첫 점이 왼쪽, 둘째 점이 오른쪽 위
    assert merged[0][0] < merged[1][0] and merged[1][1] < merged[0][1]
    for p in a + b:
        x0, y0, w, h = polygon_bbox(merged)
        assert x0 - 1 <= p[0] <= x0 + w + 1 and y0 - 1 <= p[1] <= y0 + h + 1


def test_merge_flipped_polygon_starts_at_reading_top_left():
    poly = bbox_polygon((100, 100, 200, 40))
    merged = merge_polygons([poly], 180)
    # 뒤집힌 글자는 읽는 방향의 왼쪽 위 = 이미지의 오른쪽 아래
    assert merged[0] == (300, 140)
    assert polygon_angle(merged) == 180


def line(text, bbox, angle=0.0, polygon=None):
    return OcrLine(text=text, confidence=0.9, bbox=bbox, polygon=polygon, angle=angle)


def test_grouping_does_not_merge_different_directions():
    lines = [line("Hello", (10, 10, 50, 20), 0), line("World", (65, 10, 50, 20), 30)]
    assert [ln.text for ln in group_lines(lines)] == ["Hello", "World"]


def test_grouping_merges_same_tilt_with_polygon():
    a = rotated_rect(100, 100, 60, 20, 5)
    b = rotated_rect(170, 106, 60, 20, 5)
    lines = [
        line("Hello", polygon_bbox(a), 5, a),
        line("World", polygon_bbox(b), 5, b),
    ]
    [merged] = group_lines(lines)
    assert merged.text == "Hello World"
    assert merged.angle == 5
    assert polygon_angle(merged.polygon) == pytest.approx(5, abs=1)


def test_grouping_without_polygons_keeps_none():
    lines = [line("Hello", (10, 10, 50, 20)), line("World", (65, 10, 50, 20))]
    [merged] = group_lines(lines)
    assert merged.polygon is None and merged.angle == 0
