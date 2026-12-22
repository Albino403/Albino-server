"""OCR 전에 이미지를 얼마나 줄일지 (#57, #65). 외부 라이브러리 없이 계산한다."""


def shrink_scale(size: tuple[int, int], max_side: int, min_scale: float = 0.0) -> float:
    """축소 배율 (1.0 = 그대로).

    - max_side > 0 이면 긴 변을 max_side 로 줄인다 (#57).
    - min_scale > 0 이면 그보다 작게는 줄이지 않는다 (#65). 큰 화면(1440p·4K)을 640px 로 줄이면
      크기가 고정된 작은 UI 글자(14px)가 2~3px 이 되어 사라지기 때문이다. 예: 0.375 면 14px 글자가
      적어도 약 5px 로 남는다.
    - 키우지는 않는다.
    """
    longest = max(size)
    if not max_side or longest <= max_side:
        return 1.0
    return min(1.0, max(max_side / longest, min_scale))
