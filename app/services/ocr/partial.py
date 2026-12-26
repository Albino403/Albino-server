"""바뀐 영역만 다시 OCR (#111).

직전 프레임의 축소 흑백 이미지와 새 프레임을 비교해 바뀐 영역(원본 좌표 상자)을 찾고,
그 영역만 잘라 OCR 한다. 게임처럼 대사창만 바뀌는 화면에서 화면 전체를 다시 읽지 않는다.

- 축소 이미지는 세션 메모리에만 둔다. 디스크·로그에 남기지 않는다 (NFR-06).
- PIL 만 쓴다 (numpy 는 ocr 의존성 그룹에만 있다).
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass, replace

from PIL import Image, ImageChops
from PIL.Image import Resampling

from app.services.ocr.base import OcrEngine, OcrLine

Box = tuple[int, int, int, int]  # (x, y, width, height), 원본 프레임 기준

# 비교용 축소 이미지의 긴 변. 바뀐 곳만 찾으면 되므로 OCR(OCR_MAX_SIDE, 기본 1280)보다 작게 본다.
# 1080p 에서 1/3 이라 작은 글자 한 자가 바뀌어도 몇 픽셀 차이로 잡힌다 (tests/test_partial_ocr.py)
THUMB_SIDE = 640
# 축소 흑백 이미지에서 밝기가 이만큼 넘게 다르면 바뀐 픽셀 (압축 잡음은 넘지 않게)
PIXEL_THRESHOLD = 24
# 바뀐 픽셀을 묶는 칸 크기 (축소 이미지 픽셀). 1080p 에서 24px
CELL = 8
# 바뀐 칸끼리 이 칸 수 이내면 같은 영역으로 묶는다 (단어 사이 빈칸을 잇는다)
JOIN_CELLS = 2
# 잘라 읽을 때 상자 둘레 여유 (원본 픽셀). 글자 가장자리가 잘리지 않게
PAD = 8
# 영역이 이보다 많으면 하나로 합친다 (영역마다 OCR 호출 기본 비용이 있다)
MAX_REGIONS = 4


@dataclass(frozen=True)
class Thumbnail:
    image: Image.Image  # 흑백("L"), 긴 변 THUMB_SIDE 이하
    source_size: tuple[int, int]  # 원본 프레임 (width, height)


def make_thumbnail(image: Image.Image) -> Thumbnail:
    width, height = image.size
    scale = min(1.0, THUMB_SIDE / max(width, height))
    size = (max(1, round(width * scale)), max(1, round(height * scale)))
    # BOX(면적 평균)로 줄여 압축 잡음을 누른다
    small = image.convert("L").resize(size, Resampling.BOX)
    return Thumbnail(small, (width, height))


def _changed_cells(previous: Image.Image, current: Image.Image) -> tuple[set[tuple[int, int]], int]:
    """바뀐 칸 (열, 행) 집합과 칸 크기(축소 이미지 픽셀)."""
    diff = ImageChops.difference(previous, current)
    mask = diff.point(lambda v: 255 if v > PIXEL_THRESHOLD else 0)
    if mask.getbbox() is None:
        return set(), CELL
    cols = -(-mask.width // CELL)
    rows = -(-mask.height // CELL)
    padded = Image.new("L", (cols * CELL, rows * CELL), 0)
    padded.paste(mask, (0, 0))
    # 칸 평균: 바뀐 픽셀이 하나라도 있으면 255/64 ≈ 4 이상
    grid = padded.reduce(CELL)
    values = grid.tobytes()
    return {(i % cols, i // cols) for i, v in enumerate(values) if v}, CELL


def _group_cells(cells: set[tuple[int, int]]) -> list[tuple[int, int, int, int]]:
    """가까운 칸끼리 묶어 (열0, 행0, 열1, 행1) 상자로. 끝 칸 포함."""
    groups = []
    left = set(cells)
    while left:
        start = left.pop()
        stack, members = [start], [start]
        while stack:
            cx, cy = stack.pop()
            for dx in range(-JOIN_CELLS, JOIN_CELLS + 1):
                for dy in range(-JOIN_CELLS, JOIN_CELLS + 1):
                    neighbor = (cx + dx, cy + dy)
                    if neighbor in left:
                        left.remove(neighbor)
                        stack.append(neighbor)
                        members.append(neighbor)
        xs = [c[0] for c in members]
        ys = [c[1] for c in members]
        groups.append((min(xs), min(ys), max(xs), max(ys)))
    return groups


def _intersects(a: Box, b: Box) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def _union(a: Box, b: Box) -> Box:
    x0, y0 = min(a[0], b[0]), min(a[1], b[1])
    x1 = max(a[0] + a[2], b[0] + b[2])
    y1 = max(a[1] + a[3], b[1] + b[3])
    return (x0, y0, x1 - x0, y1 - y0)


def _pad(box: Box, width: int, height: int) -> Box:
    x0, y0 = max(0, box[0] - PAD), max(0, box[1] - PAD)
    x1 = min(width, box[0] + box[2] + PAD)
    y1 = min(height, box[1] + box[3] + PAD)
    return (x0, y0, x1 - x0, y1 - y0)


def _merge_overlapping(boxes: list[Box]) -> list[Box]:
    merged = list(boxes)
    changed = True
    while changed:
        changed = False
        for i in range(len(merged)):
            for j in range(i + 1, len(merged)):
                if _intersects(merged[i], merged[j]):
                    merged[i] = _union(merged[i], merged.pop(j))
                    changed = True
                    break
            if changed:
                break
    return merged


def changed_regions(
    previous: Thumbnail | None,
    current: Thumbnail,
    previous_boxes: Sequence[Box],
    max_area: float,
) -> list[Box] | None:
    """다시 읽을 영역 (원본 좌표). [] = 바뀐 곳 없음, None = 화면 전체를 다시 읽는다.

    previous_boxes: 직전 프레임의 문장 상자. 바뀐 영역에 걸친 문장은 통째로 다시 읽도록
                    영역을 넓힌다 (문장이 반만 읽히거나 두 번 나오지 않게).
    max_area: 영역 넓이 합이 화면의 이 비율을 넘으면 None.
    """
    if previous is None or previous.source_size != current.source_size:
        return None
    if previous.image.size != current.image.size:
        return None
    cells, cell = _changed_cells(previous.image, current.image)
    if not cells:
        return []

    width, height = current.source_size
    sx = width / current.image.width
    sy = height / current.image.height
    regions = []
    for c0, r0, c1, r1 in _group_cells(cells):
        x0, y0 = int(c0 * cell * sx), int(r0 * cell * sy)
        x1 = min(width, math.ceil((c1 + 1) * cell * sx))
        y1 = min(height, math.ceil((r1 + 1) * cell * sy))
        regions.append(_pad((x0, y0, x1 - x0, y1 - y0), width, height))

    # 걸친 문장을 통째로 넣고, 넓어진 영역끼리 겹치면 합친다. 더 바뀌지 않을 때까지
    while True:
        grown = []
        for region in regions:
            for box in previous_boxes:
                if _intersects(region, box):
                    region = _union(region, _pad(box, width, height))
            grown.append(region)
        grown = _merge_overlapping(grown)
        if grown == regions:
            break
        regions = grown

    if len(regions) > MAX_REGIONS:
        union = regions[0]
        for region in regions[1:]:
            union = _union(union, region)
        regions = [union]
    area = sum(r[2] * r[3] for r in regions)
    if area > max_area * width * height:
        return None
    return sorted(regions, key=lambda r: (r[1], r[0]))


def _shift(line: OcrLine, dx: int, dy: int) -> OcrLine:
    x, y, w, h = line.bbox
    polygon = None
    if line.polygon is not None:
        polygon = tuple((px + dx, py + dy) for px, py in line.polygon)
    return replace(line, bbox=(x + dx, y + dy, w, h), polygon=polygon)


def recognize_regions(
    engine: OcrEngine, image: Image.Image, regions: Sequence[Box]
) -> list[OcrLine]:
    """영역마다 잘라 OCR 하고 좌표를 원본 프레임 기준으로 되돌린다."""
    lines: list[OcrLine] = []
    for x, y, w, h in regions:
        crop = image.crop((x, y, x + w, y + h))
        lines += [_shift(line, x, y) for line in engine.recognize(crop)]
    return lines


def inside_any(box: Box, regions: Sequence[Box]) -> bool:
    """직전 문장 상자가 다시 읽은 영역에 걸치는지. 걸치면 새 결과로 바꾼다."""
    return any(_intersects(box, region) for region in regions)
