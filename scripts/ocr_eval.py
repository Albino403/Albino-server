"""실제 스크린샷 OCR 채점 (#7). 위치 없이 문장 내용으로 정답과 인식 결과를 맞춘다.

PaddleOCR 없이 import 할 수 있어야 한다 (tests/test_ocr_eval.py).
"""

from dataclasses import dataclass, field

# 정답 문장과 이만큼 비슷해야 "같은 문장을 읽었다"고 본다. 그보다 낮으면 놓친 것으로 센다
MATCH_SIMILARITY = 0.5


def levenshtein(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def normalize(text: str) -> str:
    """연속 공백만 하나로. 대소문자·문장부호는 그대로 비교한다 (번역 결과가 달라질 수 있으므로)."""
    return " ".join(text.split())


def similarity(truth: str, pred: str) -> float:
    """1 - 편집 거리 / 정답 길이. 0~1."""
    truth, pred = normalize(truth), normalize(pred)
    if not truth:
        return 1.0 if not pred else 0.0
    return max(0.0, 1 - levenshtein(truth, pred) / len(truth))


@dataclass
class Prediction:
    text: str
    confidence: float


@dataclass
class Match:
    truth: str
    pred: Prediction | None
    similarity: float

    @property
    def exact(self) -> bool:
        return self.pred is not None and normalize(self.pred.text) == normalize(self.truth)


@dataclass
class ImageScore:
    matches: list[Match]
    # 정답 어디에도 맞지 않은 인식 결과 (오검출)
    extras: list[Prediction] = field(default_factory=list)

    @property
    def lines(self) -> int:
        return len(self.matches)

    @property
    def exact(self) -> int:
        return sum(m.exact for m in self.matches)

    @property
    def found(self) -> int:
        return sum(m.pred is not None for m in self.matches)

    @property
    def char_acc(self) -> list[float]:
        return [m.similarity for m in self.matches]

    @property
    def symbol_extras(self) -> int:
        """오검출 중 글자 없이 숫자·기호만인 것 (게임 수치·아이콘). 번역 대상이 아니라 덜 해롭다."""
        return sum(not any(ch.isalpha() for ch in p.text) for p in self.extras)


def score(truth: list[str], preds: list[Prediction]) -> ImageScore:
    """비슷한 쌍부터 하나씩 짝짓는다 (정답·인식 결과는 한 번씩만 쓴다)."""
    pairs = sorted(
        (
            (similarity(t, p.text), ti, pi)
            for ti, t in enumerate(truth)
            for pi, p in enumerate(preds)
        ),
        reverse=True,
    )
    matched: dict[int, tuple[int, float]] = {}
    used: set[int] = set()
    for sim, ti, pi in pairs:
        if sim < MATCH_SIMILARITY:
            break
        if ti in matched or pi in used:
            continue
        matched[ti] = (pi, sim)
        used.add(pi)

    matches = [
        Match(t, preds[matched[ti][0]], matched[ti][1]) if ti in matched else Match(t, None, 0.0)
        for ti, t in enumerate(truth)
    ]
    extras = [p for pi, p in enumerate(preds) if pi not in used]
    return ImageScore(matches, extras)


@dataclass
class ThresholdRow:
    threshold: float
    exact: int
    found: int
    lines: int
    extras: int
    # 기준값 때문에 버려진 정답 문장 (기준이 0 일 때는 찾았던 것)
    dropped: int


def sweep_thresholds(
    cases: list[tuple[list[str], list[Prediction]]], thresholds: list[float]
) -> list[ThresholdRow]:
    """신뢰도 기준값마다 그 미만을 버렸을 때 정답 수·오검출 수 (OCR_MIN_CONFIDENCE 조정용)."""
    base_found = sum(score(t, p).found for t, p in cases)
    rows = []
    for th in thresholds:
        scores = [score(t, [p for p in preds if p.confidence >= th]) for t, preds in cases]
        found = sum(s.found for s in scores)
        rows.append(
            ThresholdRow(
                threshold=th,
                exact=sum(s.exact for s in scores),
                found=found,
                lines=sum(s.lines for s in scores),
                extras=sum(len(s.extras) for s in scores),
                dropped=max(0, base_found - found),
            )
        )
    return rows
