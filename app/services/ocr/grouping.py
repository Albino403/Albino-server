"""같은 줄의 인접한 단어 상자를 문장 단위로 묶는다. (OCR-03)"""

from app.services.ocr.base import OcrLine


def _vertical_overlap(a: OcrLine, b: OcrLine) -> float:
    ay0, ay1 = a.bbox[1], a.bbox[1] + a.bbox[3]
    by0, by1 = b.bbox[1], b.bbox[1] + b.bbox[3]
    overlap = min(ay1, by1) - max(ay0, by0)
    return max(0, overlap) / max(1, min(a.bbox[3], b.bbox[3]))


def _merge(group: list[OcrLine]) -> OcrLine:
    if len(group) == 1:
        return group[0]
    x0 = min(ln.bbox[0] for ln in group)
    y0 = min(ln.bbox[1] for ln in group)
    x1 = max(ln.bbox[0] + ln.bbox[2] for ln in group)
    y1 = max(ln.bbox[1] + ln.bbox[3] for ln in group)
    total = sum(len(ln.text) for ln in group) or 1
    confidence = sum(ln.confidence * len(ln.text) for ln in group) / total
    return OcrLine(
        text=" ".join(ln.text for ln in group),
        confidence=confidence,
        bbox=(x0, y0, x1 - x0, y1 - y0),
    )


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
            if _vertical_overlap(last, line) >= min_overlap and -0.3 * height <= gap <= limit:
                group.append(line)
                break
        else:
            groups.append([line])

    merged = [_merge(g) for g in groups]
    return sorted(merged, key=lambda ln: (ln.bbox[1], ln.bbox[0]))
