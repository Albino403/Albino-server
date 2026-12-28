"""같은 줄의 인접한 단어 상자를 문장 단위로 묶는다. (OCR-03)"""

from app.services.language import is_japanese_char
from app.services.ocr.base import OcrLine
from app.services.ocr.geometry import bbox_polygon, merge_polygons, normalize_angle

# 기울기가 이만큼(도) 넘게 다르면 같은 줄로 묶지 않는다 (OCR-08)
MAX_ANGLE_DIFF = 10.0


def _vertical_overlap(a: OcrLine, b: OcrLine) -> float:
    ay0, ay1 = a.bbox[1], a.bbox[1] + a.bbox[3]
    by0, by1 = b.bbox[1], b.bbox[1] + b.bbox[3]
    overlap = min(ay1, by1) - max(ay0, by0)
    return max(0, overlap) / max(1, min(a.bbox[3], b.bbox[3]))


def join_texts(texts: list[str]) -> str:
    """공백으로 잇는다. 띄어쓰기가 없는 일본어끼리 만나는 곳은 그대로 붙인다."""
    joined = texts[0]
    for text in texts[1:]:
        glue = _no_space(joined[-1:]) and _no_space(text[:1])
        joined += text if glue else f" {text}"
    return joined


def _no_space(ch: str) -> bool:
    return bool(ch) and (ch in "、。！？…「」『』（）" or is_japanese_char(ch))


def merge_group(group: list[OcrLine]) -> OcrLine:
    """여러 결과를 하나로. 글자는 잇고(join_texts), 상자는 감싸고, 신뢰도는 글자 수 가중 평균."""
    if len(group) == 1:
        return group[0]
    x0 = min(ln.bbox[0] for ln in group)
    y0 = min(ln.bbox[1] for ln in group)
    x1 = max(ln.bbox[0] + ln.bbox[2] for ln in group)
    y1 = max(ln.bbox[1] + ln.bbox[3] for ln in group)
    total = sum(len(ln.text) for ln in group) or 1
    confidence = sum(ln.confidence * len(ln.text) for ln in group) / total
    polygon = None
    angle = group[0].angle
    if any(ln.polygon for ln in group):
        polygon = merge_polygons([ln.polygon or bbox_polygon(ln.bbox) for ln in group], angle)
    return OcrLine(
        text=join_texts([ln.text for ln in group]),
        confidence=confidence,
        bbox=(x0, y0, x1 - x0, y1 - y0),
        polygon=polygon,
        angle=angle,
    )


def _same_direction(a: OcrLine, b: OcrLine) -> bool:
    return abs(normalize_angle(a.angle - b.angle)) <= MAX_ANGLE_DIFF


def group_lines(
    lines: list[OcrLine], max_gap_ratio: float = 0.8, min_overlap: float = 0.5
) -> list[OcrLine]:
    """
    - 세로로 min_overlap(작은 상자 높이 기준) 이상 겹치고
    - 가로 간격이 글자 높이 * max_gap_ratio 이하면 같은 문장으로 본다.
    결과는 위→아래, 왼쪽→오른쪽 순서.
    """
    groups: list[list[OcrLine]] = []
    for line in sorted(lines, key=lambda ln: ln.bbox[0]):
        height = line.bbox[3]
        for group in groups:
            last = group[-1]
            gap = line.bbox[0] - (last.bbox[0] + last.bbox[2])
            limit = max(height, last.bbox[3]) * max_gap_ratio
            if (
                _same_direction(last, line)
                and _vertical_overlap(last, line) >= min_overlap
                and -0.3 * height <= gap <= limit
            ):
                group.append(line)
                break
        else:
            groups.append([line])

    merged = [merge_group(g) for g in groups]
    return sorted(merged, key=lambda ln: (ln.bbox[1], ln.bbox[0]))
