"""기울어진 글자 상자 계산 (OCR-08). 외부 라이브러리 없이 계산한다.

좌표계는 이미지 기준: 원점 왼쪽 위, x 는 오른쪽, y 는 아래.
각도(angle)는 글자를 읽는 방향의 기울기(도). 0 = 똑바로, 시계 방향이 +,
범위 (-180, 180]. 예: 반시계로 15도 기운 간판 -15, 위로 읽는 세로 글자 -90, 뒤집힌 글자 180.
Flutter 의 Transform.rotate 도 시계 방향이 + 라서 라디안으로만 바꾸면 그대로 쓸 수 있다.
"""

import math

Point = tuple[int, int]
Polygon = tuple[Point, Point, Point, Point]

# PaddleOCR 은 세로/가로 비가 이 값 이상인 상자를 세로 글자로 보고 90도 돌려 읽는다
VERTICAL_RATIO = 1.5


def normalize_angle(deg: float) -> float:
    deg = math.fmod(deg, 360.0)
    if deg <= -180:
        deg += 360
    elif deg > 180:
        deg -= 360
    return round(deg, 1)


def polygon_angle(polygon: Polygon, flipped: bool = False) -> float:
    """상자 네 점(왼쪽 위부터 시계 방향)으로 읽는 방향의 각도를 구한다.

    길쭉한 세로 상자는 긴 변(위 → 아래)을 읽는 방향으로 본다.
    flipped: 글자 방향 판별 결과가 180도 (PaddleOCR textline_orientation_angles == 1).
    """
    (x0, y0), (x1, y1), (x2, y2), _ = polygon
    top = (x1 - x0, y1 - y0)
    side = (x2 - x1, y2 - y1)
    if math.hypot(*side) >= math.hypot(*top) * VERTICAL_RATIO:
        dx, dy = side
    else:
        dx, dy = top
    angle = math.degrees(math.atan2(dy, dx))
    return normalize_angle(angle + (180 if flipped else 0))


def bbox_polygon(bbox: tuple[int, int, int, int]) -> Polygon:
    x, y, w, h = bbox
    return ((x, y), (x + w, y), (x + w, y + h), (x, y + h))


def polygon_bbox(points: list[Point] | Polygon) -> tuple[int, int, int, int]:
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return (min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))


def merge_polygons(polygons: list[Polygon], angle: float) -> Polygon:
    """같은 방향의 상자 여러 개를 감싸는 기운 상자 하나 (문장 묶기용).

    점들을 -angle 만큼 돌려 똑바로 세운 뒤 감싸는 사각형을 구하고 다시 돌린다.
    결과 점 순서는 읽는 방향 기준 왼쪽 위부터 시계 방향.
    """
    rad = math.radians(angle)
    cos, sin = math.cos(rad), math.sin(rad)
    points = [p for poly in polygons for p in poly]
    # 읽는 방향 축(u)과 그에 수직인 아래 방향 축(v)으로 투영
    us = [x * cos + y * sin for x, y in points]
    vs = [-x * sin + y * cos for x, y in points]
    u0, u1, v0, v1 = min(us), max(us), min(vs), max(vs)

    def back(u: float, v: float) -> Point:
        return (round(u * cos - v * sin), round(u * sin + v * cos))

    return (back(u0, v0), back(u1, v0), back(u1, v1), back(u0, v1))
