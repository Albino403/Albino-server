"""scripts/ocr_load_check.py 의 화면 만들기·판정·권장 (#106). PaddleOCR 없이 확인한다."""

import argparse
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import ImageChops

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))  # 같은 폴더의 bench_onednn 을 가져온다
spec = importlib.util.spec_from_file_location("ocr_load_check", SCRIPTS / "ocr_load_check.py")
check = importlib.util.module_from_spec(spec)
sys.modules["ocr_load_check"] = check  # dataclass 가 모듈을 찾을 수 있게
spec.loader.exec_module(check)

Row = check.Row


def rows(*pairs, label="현재"):
    return [Row(label, n, s, n, 1.0) for n, s in pairs]


# ---------- 합성 화면 ----------


@pytest.mark.parametrize("lines", [1, 5, 60])
def test_screen_has_requested_unique_lines(lines):
    screen = check.make_screen(1920, 1080, lines)
    assert screen.image.size == (1920, 1080)
    assert len(screen.texts) == lines
    assert len(set(screen.texts)) == lines  # 정답이 겹치지 않는다


def test_screen_is_deterministic():
    a = check.make_screen(1280, 720, 20)
    b = check.make_screen(1280, 720, 20)
    assert a.texts == b.texts
    assert a.image.tobytes() == b.image.tobytes()


def test_screen_draws_text():
    screen = check.make_screen(1280, 720, 5)
    colors = screen.image.getcolors(maxcolors=1_000_000)
    assert len(colors) > 1  # 배경만 있는 빈 화면이 아니다


def test_screen_with_changed_lines_differs_only_at_the_end():
    """changed: 마지막 몇 줄만 바뀐 화면 (대사만 바뀐 게임 화면, #111)."""
    before = check.make_screen(1920, 1080, 20)
    after = check.make_screen(1920, 1080, 20, changed=3)
    assert after.texts[:17] == before.texts[:17]
    assert not set(after.texts[17:]) & set(before.texts[17:])
    box = ImageChops.difference(before.image, after.image).getbbox()
    assert box is not None and box[1] > 1080 * 0.6  # 아래쪽만 바뀌었다


# ---------- 정확도·판정 ----------


def test_accuracy_ignores_case_and_spaces():
    truth = ["Open the  door", "Return to castle"]
    assert check.accuracy(["open the door", "RETURN TO CASTLE"], truth) == 1.0
    assert check.accuracy(["open the door"], truth) == 0.5
    assert check.accuracy([], []) == 1.0


@pytest.mark.parametrize(
    ("seconds", "timeout", "mark"),
    [
        (0.5, 5, "✅"),
        (2.0, 5, "✅"),
        (4.9, 5, "⚠️"),
        (5.1, 5, "❌"),
        # 서버 제한이 15초여도 앱이 12초에 포기하므로 번역 몫 1.5초를 뺀 10.5초가 한계
        (10.0, 15, "⚠️"),
        (11.0, 15, "❌"),
    ],
)
def test_judge(seconds, timeout, mark):
    assert check.judge(seconds, timeout) == mark


def test_fit_per_line_and_max_lines():
    base, per_line = check.fit_per_line([(5, 0.7), (20, 2.2), (40, 4.2), (60, 6.2)])
    assert base == pytest.approx(0.2)
    assert per_line == pytest.approx(0.1)
    assert check.max_lines_within(base, per_line, 2.0) == 18
    assert check.fit_per_line([(10, 2.0)]) == (0.0, 0.2)
    assert check.max_lines_within(0.0, 0.0, 2.0) == 10_000


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [(6.2, 9), (7.5, 10), (10.3, None), (12.0, None)],
)
def test_suggested_timeout_stays_inside_app_limit(seconds, expected):
    assert check.suggested_timeout(seconds) == expected


# ---------- 권장 ----------


def recs(machine="arm64", power="전원 연결", mkldnn=False, orientation=False, timeout=5, data=None):
    return check.recommendations(machine, power, mkldnn, orientation, timeout, data)


def test_recommendations_all_fast():
    out = recs(data=rows((5, 0.3), (20, 0.8), (60, 1.9)))
    assert any("바꿀 필요 없다" in r for r in out)


def test_recommendations_suggest_timeout_when_reachable():
    out = recs(data=rows((5, 0.6), (60, 6.2)))
    assert any("OCR_TIMEOUT_SECONDS=9" in r for r in out)


def test_recommendations_too_slow_for_app():
    out = recs(data=rows((5, 2.0), (60, 25.0)))
    assert any("선택 영역 번역" in r for r in out)
    assert not any("OCR_TIMEOUT_SECONDS=" in r for r in out)


def test_recommendations_x86_battery_orientation():
    out = recs(machine="AMD64", power="배터리 (느려질 수 있음)", orientation=True,
               data=rows((5, 1.0), (20, 4.0)))  # fmt: skip
    text = " ".join(out)
    assert "--mkldnn both" in text
    assert "전원을 연결" in text
    assert "--compare-orientation" in text


def test_recommendations_skip_mkldnn_on_apple_silicon():
    out = recs(data=rows((5, 1.0), (20, 4.0)))
    assert not any("--mkldnn" in r for r in out)


def test_recommendations_empty():
    assert recs(data=[]) == []


def test_compare_batch_picks_the_other_size():
    assert check.compare_batch(1) == 6  # 서버 기본(1)이면 PaddleOCR 기본(6)과 비교
    assert check.compare_batch(6) == 1
    assert check.compare_batch(4) == 1


def batch_recs(batch, machine="arm64"):
    data = rows((5, 0.3), (20, 0.8))
    return " ".join(check.recommendations(machine, "전원 연결", False, False, 5, data, batch=batch))


def test_recommendations_batch_not_one_suggests_compare():
    assert "OCR_REC_BATCH_SIZE=6" in batch_recs(6)
    assert "--compare-batch" in batch_recs(6)


def test_recommendations_batch_one_on_x86_suggests_compare():
    assert "--compare-batch" in batch_recs(1, machine="x86_64")
    assert "--compare-batch" not in batch_recs(1)  # Apple Silicon 은 이미 쟀다
    assert "--compare-batch" not in batch_recs(None, machine="x86_64")  # 이미 비교함


# ---------- 측정·출력 ----------


def test_measure_partial_reads_less_than_full_screen():
    from app.services.ocr import OcrLine

    class Recorder:
        def __init__(self):
            self.sizes = []

        def recognize(self, image):
            self.sizes.append(image.size)
            return [OcrLine("x", 0.9, (0, 0, 10, 10))]

    engine = Recorder()
    got = check.measure_partial(engine, 1280, 720, [20], changed=2, runs=1, max_area=0.4)
    assert [r.label for r in got] == ["화면 전체 (2줄 바뀜)", "바뀐 영역만 (2줄 바뀜)"]
    assert all(r.lines == 20 for r in got)
    # 직전 화면 1번 + 화면 전체 1번은 전체 크기, 바뀐 영역만은 더 작은 조각
    assert engine.sizes[:2] == [(1280, 720), (1280, 720)]
    assert all(w * h < 1280 * 720 * 0.4 for w, h in engine.sizes[2:])


def test_measure_uses_median_and_scores():
    screen = check.make_screen(640, 360, 2)
    calls = []

    def recognize(image):
        calls.append(image)
        return [SimpleNamespace(text=screen.texts[0])]

    got = check.measure("가짜", recognize, [screen], runs=3)
    assert len(calls) == 3
    assert got[0].lines == 2
    assert got[0].found == 1
    assert got[0].accuracy == 0.5


def test_render_has_tables_and_marks():
    text = check.render(
        {"CPU": "테스트"},
        {"화면": "1920x1080"},
        rows((5, 0.5), (60, 6.0)),
        5,
        ["권장 한 줄"],
    )
    assert "| CPU | 테스트 |" in text
    assert "| 현재 | 5 | 0.50초 | 5 | 100% | ✅ |" in text
    assert "| 현재 | 60 | 6.00초 | 60 | 100% | ❌ |" in text
    assert "- 권장 한 줄" in text


def test_parse_args():
    assert check.parse_size("2560x1600") == (2560, 1600)
    assert check.parse_lines("40,5,5") == [5, 40]
    for bad in ("big", "100x100"):
        with pytest.raises(argparse.ArgumentTypeError):
            check.parse_size(bad)
    for bad in ("a,b", "0"):
        with pytest.raises(argparse.ArgumentTypeError):
            check.parse_lines(bad)
