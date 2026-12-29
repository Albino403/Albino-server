"""두 줄 이상으로 나뉜 한 문장(자막·대화창)을 블록 하나로 합친다 (#119).

OCR 은 줄 단위로 블록을 만들어(OCR-03, grouping.py) 두 줄짜리 자막이 줄마다 따로 번역됐다.
예: "I've been searching for him / for a very long time."
    → "나는 그를 찾아 헤매고 있다 / 아주 오랫동안."
한국어는 어순이 달라 한 문장으로 번역해야 자연스럽다.

합친 블록의 bbox 는 줄들을 감싸는 상자다. 앱은 bbox 안에서 번역문을 줄바꿈해 그린다.
OCR 엔진과 상관없이 쓰도록 엔진 밖(frame.py)에서 적용한다.
"""

import math

from app.services.language import detect_language
from app.services.ocr.base import OcrLine
from app.services.ocr.geometry import normalize_angle
from app.services.ocr.grouping import merge_group

# 줄 사이 세로 간격이 글자 높이의 이 배수보다 넓으면 다른 덩어리
MAX_LINE_GAP_RATIO = 0.8
# 두 줄 글자 높이 비율이 이보다 크면 다른 글 (제목과 본문 등)
MAX_HEIGHT_RATIO = 1.3
# 왼쪽 끝이나 가운데가 글자 높이의 이 배수 안에서 맞아야 한다 (왼쪽 정렬 대화창, 가운데 정렬 자막)
MAX_ALIGN_RATIO = 1.5
# 이보다 기운 글자는 합치지 않는다 (위아래 판단이 맞지 않음, OCR-08)
MAX_ANGLE = 10.0
# 아랫줄 첫 글자를 볼 때 건너뛰는 앞 문자 (따옴표·괄호·대시)
_LEADING = "\"'“‘(«-–— "


# 윗줄이 이 문자로 끝나도 문장이 이어질 수 있다 (글자 말고)
_CONTINUING_END = ",;-–—"


# 일본어는 대소문자가 없어 문장 부호와 조사로 이어지는지 본다
_JA_SENTENCE_END = "。！？!?…」』"
_JA_PARTICLES = "はがをにでとのもへやて"
# 이보다 짧은 줄은 메뉴 단어("もちもの" / "そうび")일 수 있어 조사만으로 잇지 않는다
_JA_MIN_CHARS = 6


def _continues_japanese(upper: str, lower: str) -> bool:
    """쉼표나 조사로 끝난 줄, 또는 아랫줄에서 문장 부호로 끝나는 줄만 잇는다."""
    if upper[-1] in "、,":
        return True
    if upper[-1] in _JA_SENTENCE_END or len(upper) < _JA_MIN_CHARS:
        return False
    return upper[-1].isalpha() and (
        upper[-1] in _JA_PARTICLES or lower.rstrip()[-1:] in tuple(_JA_SENTENCE_END)
    )


def _continues_text(upper: str, lower: str) -> bool:
    """문장이 다음 줄로 이어지는가.

    - 윗줄이 글자나 쉼표 등으로 끝난다. 숫자·기호로 끝나는 값("Transfer: £17,430")은
      아래에 잘못 읽은 소문자 조각이 있어도 합치지 않는다 (실제 스크린샷에서 확인)
    - 그리고 아랫줄이 소문자로 시작하거나 윗줄이 쉼표로 끝난다.
      메뉴("New Game" / "Continue")나 각각 끝난 두 문장("...last night." / "We need...")은
      아랫줄이 대문자로 시작해 합치지 않는다.
    - 일본어는 _continues_japanese 로 따로 본다.
    """
    upper = upper.rstrip()
    if upper and "ja" in (detect_language(upper), detect_language(lower)):
        # 한자만 있는 줄은 zh 로 나오므로 한쪽만 일본어여도 된다
        if {detect_language(upper), detect_language(lower)} <= {"ja", "zh"}:
            return _continues_japanese(upper, lower)
    if not upper or not (upper[-1].isalpha() or upper[-1] in _CONTINUING_END):
        return False
    first = lower.lstrip(_LEADING)[:1]
    return first.islower() or upper.endswith(",")


def _text_height(line: OcrLine) -> float:
    """기울기만큼 커진 부분을 뺀 글자 높이.

    OCR 은 똑바른 줄도 1도쯤 기운 상자로 줄 때가 있다. 긴 줄은 그만큼 bbox 가 높아져
    같은 크기의 글자도 다른 크기로 보인다.
    """
    _, _, w, h = line.bbox
    angle = math.radians(abs(normalize_angle(line.angle)))
    return (h * math.cos(angle) - w * math.sin(angle)) / math.cos(2 * angle)


def continues(upper: OcrLine, lower: OcrLine) -> bool:
    """lower 가 upper 바로 아래에서 이어지는 같은 문장의 다음 줄인가."""
    if (
        abs(normalize_angle(upper.angle)) > MAX_ANGLE
        or abs(normalize_angle(lower.angle)) > MAX_ANGLE
    ):
        return False
    ux, uy, uw, uh = upper.bbox
    lx, ly, lw, lh = lower.bbox
    heights = _text_height(upper), _text_height(lower)
    if min(heights) <= 0 or max(heights) / min(heights) > MAX_HEIGHT_RATIO:
        return False
    small, big = min(uh, lh), max(uh, lh)
    gap = ly - (uy + uh)
    if not -0.3 * small <= gap <= MAX_LINE_GAP_RATIO * big:
        return False
    limit = MAX_ALIGN_RATIO * big
    left_aligned = abs(ux - lx) <= limit
    centered = abs((ux + uw / 2) - (lx + lw / 2)) <= limit
    if not (left_aligned or centered):
        return False
    return _continues_text(upper.text, lower.text)


def merge_continued_lines(lines: list[OcrLine]) -> list[OcrLine]:
    """이어지는 줄을 위에서부터 묶는다 (세 줄 이상도). 결과는 위→아래, 왼쪽→오른쪽 순서."""
    ordered = sorted(lines, key=lambda ln: (ln.bbox[1], ln.bbox[0]))
    used = [False] * len(ordered)
    merged: list[OcrLine] = []
    for i, line in enumerate(ordered):
        if used[i]:
            continue
        used[i] = True
        group = [line]
        while True:
            # 바로 아래 줄 중 이어지는 것 (위에서부터 보므로 가장 가까운 줄이 먼저)
            nxt = next(
                (
                    j
                    for j in range(i + 1, len(ordered))
                    if not used[j] and continues(group[-1], ordered[j])
                ),
                None,
            )
            if nxt is None:
                break
            used[nxt] = True
            group.append(ordered[nxt])
        merged.append(merge_group(group))
    return sorted(merged, key=lambda ln: (ln.bbox[1], ln.bbox[0]))
