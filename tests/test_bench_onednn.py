"""OCR 벤치마크 공용 --mkldnn 옵션 (scripts/bench_onednn.py, #7). PaddleOCR 없이 확인한다."""

import argparse
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import bench_onednn  # noqa: E402


def parse(*argv: str) -> argparse.Namespace:
    ap = argparse.ArgumentParser()
    bench_onednn.add_argument(ap)
    return ap.parse_args(list(argv))


def test_default_is_off_like_server_setting():
    assert parse().mkldnn == "off"
    assert bench_onednn.modes("off") == [False]


@pytest.mark.parametrize(("choice", "expected"), [("on", [True]), ("both", [False, True])])
def test_modes_measure_off_first(choice, expected):
    assert bench_onednn.modes(parse("--mkldnn", choice).mkldnn) == expected


def test_rejects_unknown_choice():
    with pytest.raises(SystemExit):
        parse("--mkldnn", "yes")


def test_label():
    assert bench_onednn.label(True) == "켬"
    assert bench_onednn.label(False) == "끔"


def test_warmup_image_has_text():
    # 빈 이미지면 인식 모델까지 가지 않아 oneDNN 오류를 놓칠 수 있다
    img = bench_onednn.warmup_image().convert("L")
    assert img.getextrema()[0] < 128


class FakeEngine:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls = 0

    def recognize(self, image):
        self.calls += 1
        if self.error:
            raise self.error
        return []


def test_start_returns_warmed_engine():
    engine, error = bench_onednn.start(FakeEngine)
    assert error is None
    assert isinstance(engine, FakeEngine)
    assert engine.calls == 1


def test_start_reports_first_inference_failure():
    # x86 + oneDNN 에서 첫 추론이 실패하는 모습 (#71)
    err = NotImplementedError(
        "(Unimplemented) ConvertPirAttribute2RuntimeAttribute not support\n  (at onednn.cc:116)"
    )
    engine, error = bench_onednn.start(lambda: FakeEngine(err))
    assert engine is None
    assert error == (
        "NotImplementedError: (Unimplemented) ConvertPirAttribute2RuntimeAttribute not support"
    )


def test_start_reports_load_failure_and_trims():
    def broken():
        raise RuntimeError("x" * 500)

    engine, error = bench_onednn.start(broken)
    assert engine is None
    assert error.startswith("RuntimeError: x")
    assert len(error) == 200


def test_start_error_without_message():
    engine, error = bench_onednn.start(lambda: FakeEngine(RuntimeError()))
    assert engine is None
    assert error == "RuntimeError: "
