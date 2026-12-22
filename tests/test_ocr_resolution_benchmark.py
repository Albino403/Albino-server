"""scripts/ocr_resolution_benchmark.py 의 화면 만들기·축소 계산 (#65). PaddleOCR 없이 확인한다."""

import importlib.util
import sys
import types
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))  # 벤치마크가 같은 폴더의 ocr_benchmark 를 가져온다
spec = importlib.util.spec_from_file_location(
    "ocr_resolution_benchmark", SCRIPTS / "ocr_resolution_benchmark.py"
)
bench = importlib.util.module_from_spec(spec)
sys.modules["ocr_resolution_benchmark"] = bench  # dataclass 가 모듈을 찾을 수 있게
spec.loader.exec_module(bench)


def has_fonts() -> bool:
    paths = bench.FONTS["sans"] + bench.FALLBACK_FONTS["sans"]
    return any(Path(p).exists() for p in paths)


needs_fonts = pytest.mark.skipif(not has_fonts(), reason="Arial·DejaVu 글꼴 없음")


@needs_fonts
@pytest.mark.parametrize("res", list(bench.RESOLUTIONS))
def test_scene_has_resolution_and_boxes_inside(res):
    w, h = bench.RESOLUTIONS[res]
    scene = bench.make_scene(res, w, h)
    assert scene.image.size == (w, h)
    assert len(scene.scaled) == len(bench.SCALED_LINES)
    assert len(scene.small) == len(bench.SMALL_LINES)
    for line in scene.scaled + scene.small:
        b = line["bbox"]
        assert 0 <= b["x"] and b["x"] + b["width"] <= w
        assert 0 <= b["y"] and b["y"] + b["height"] <= h


@needs_fonts
def test_small_text_keeps_fixed_size_while_dialog_scales():
    """작은 UI 글자는 해상도와 상관없이 같은 크기, 대화창 글자는 해상도에 비례한다."""
    hd = bench.make_scene("1080p", *bench.RESOLUTIONS["1080p"])
    uhd = bench.make_scene("4k", *bench.RESOLUTIONS["4k"])
    small_hd = [s["bbox"]["height"] for s in hd.small]
    small_uhd = [s["bbox"]["height"] for s in uhd.small]
    assert small_hd == small_uhd
    assert uhd.scaled[0]["bbox"]["height"] >= 1.8 * hd.scaled[0]["bbox"]["height"]


@pytest.mark.parametrize(
    ("px", "size", "max_side", "expected"),
    [
        (14, (3840, 2160), 640, 14 * 640 / 3840),  # 4K → 640: 1/6
        (14, (1920, 1080), 640, 14 * 640 / 1920),
        (14, (1280, 720), 1280, 14.0),  # 이미 작으면 그대로
        (14, (3840, 2160), 0, 14.0),  # 0 = 원본
    ],
)
def test_shrunk_px(px, size, max_side, expected):
    assert bench.shrunk_px(px, *size, max_side) == pytest.approx(expected)


def test_shrunk_px_with_min_scale():
    """하한 0.375 면 4K 에서도 14px 글자가 약 5px 로 남는다."""
    assert bench.shrunk_px(14, 3840, 2160, 640, 0.375) == pytest.approx(5.25)


class FakePaddle:
    """oneDNN 을 켜면 첫 추론이 실패하는 x86 흉내 (#71)."""

    def __init__(self, max_side=0, min_scale=0.0, enable_mkldnn=False):
        self.enable_mkldnn = enable_mkldnn

    def recognize(self, image):
        if self.enable_mkldnn:
            raise NotImplementedError("ConvertPirAttribute2RuntimeAttribute not support")
        return []


@needs_fonts
def test_run_records_onednn_failure_and_keeps_measuring(monkeypatch):
    """--mkldnn both 에서 켠 상태가 실패해도 끈 상태 결과는 남고, 실패는 행으로 기록된다."""
    # CI 에는 numpy·PaddleOCR 가 없으므로 모듈째 가짜로 바꾼다
    monkeypatch.setitem(
        sys.modules, "app.services.ocr.paddle", types.SimpleNamespace(PaddleOcrEngine=FakePaddle)
    )
    rows = bench.run(["720p"], [640], runs=1, mkldnn_modes=[False, True])
    assert [r["mkldnn"] for r in rows] == [False, True]
    assert "error" not in rows[0] and rows[0]["resolution"].startswith("720p")
    assert rows[1]["error"].startswith("NotImplementedError: ConvertPirAttribute")
