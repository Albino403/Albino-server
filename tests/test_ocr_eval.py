"""scripts/ocr_eval.py: 실제 스크린샷 채점 (#7)."""

import importlib.util
import sys
from pathlib import Path

import pytest

EVAL_PATH = Path(__file__).resolve().parent.parent / "scripts" / "ocr_eval.py"
spec = importlib.util.spec_from_file_location("ocr_eval", EVAL_PATH)
ocr_eval = importlib.util.module_from_spec(spec)
sys.modules["ocr_eval"] = ocr_eval  # dataclass 가 모듈을 찾을 수 있게
spec.loader.exec_module(ocr_eval)

P = ocr_eval.Prediction


def test_similarity():
    assert ocr_eval.similarity("New Game", "New Game") == 1.0
    assert ocr_eval.similarity("New Game", "New  Game ") == 1.0  # 공백만 다름
    assert ocr_eval.similarity("New Game", "New Gane") == pytest.approx(1 - 1 / 8)
    assert ocr_eval.similarity("Hi", "completely different") == 0.0
    assert ocr_eval.similarity("", "") == 1.0


def test_score_matches_by_text_regardless_of_order():
    s = ocr_eval.score(
        ["New Game", "Options", "Quit"],
        [P("Quit", 0.99), P("0ptions", 0.8), P("New Game", 0.97)],
    )
    assert (s.lines, s.exact, s.found) == (3, 2, 3)
    assert s.extras == []
    assert s.matches[1].pred.text == "0ptions"
    assert s.matches[1].similarity == pytest.approx(1 - 1 / 7)


def test_score_counts_missed_and_extras():
    s = ocr_eval.score(
        ["The bridge collapsed.", "Elder Maren"], [P("Elder Maren", 0.9), P("~~", 0.3)]
    )
    assert (s.exact, s.found) == (1, 1)
    assert s.matches[0].pred is None
    assert s.char_acc == [0.0, 1.0]
    assert [p.text for p in s.extras] == ["~~"]


def test_symbol_extras_counts_only_text_without_letters():
    s = ocr_eval.score(
        ["Start"], [P("Start", 0.9), P("£4,935", 0.9), P("+0+", 0.7), P("Gold", 0.9)]
    )
    assert len(s.extras) == 3
    assert s.symbol_extras == 2  # 숫자·기호만: "£4,935", "+0+"


def test_each_prediction_is_used_once():
    s = ocr_eval.score(["Start", "Start"], [P("Start", 0.9)])
    assert s.found == 1
    assert s.extras == []


def test_sweep_thresholds():
    cases = [
        (["New Game", "Options"], [P("New Game", 0.95), P("Options", 0.45), P("~#", 0.3)]),
        (["Quit"], [P("Quit", 0.6), P("lll", 0.55)]),
    ]
    rows = ocr_eval.sweep_thresholds(cases, [0.0, 0.5, 0.7])
    summary = [(r.threshold, r.found, r.extras, r.dropped) for r in rows]
    assert summary == [
        (0.0, 3, 2, 0),
        (0.5, 2, 1, 1),  # Options(0.45) 를 잃고 ~#(0.3) 를 지움
        (0.7, 1, 0, 2),
    ]
    assert all(r.lines == 3 for r in rows)
