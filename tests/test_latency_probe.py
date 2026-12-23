"""scripts/latency_probe.py: 왕복 지연 측정 (#8). TestClient 로 서버 없이 확인한다."""

import importlib.util
import sys
from pathlib import Path

import pytest
from PIL import Image

PROBE_PATH = Path(__file__).resolve().parent.parent / "scripts" / "latency_probe.py"
spec = importlib.util.spec_from_file_location("latency_probe", PROBE_PATH)
probe = importlib.util.module_from_spec(spec)
sys.modules["latency_probe"] = probe  # dataclass 가 모듈을 찾을 수 있게
spec.loader.exec_module(probe)

IMG = Image.new("RGB", (320, 180), "white")


@pytest.mark.parametrize("fmt", ["png", "jpeg"])
def test_integrated_flow(client, fmt):
    sample = probe.probe_integrated(client, IMG, fmt, "f1")
    assert sample.encode >= 0
    assert sample.roundtrip > 0
    assert set(sample.server) == {"decode", "ocr", "translate", "server_other"}
    assert sample.total >= sample.roundtrip


def test_split_flow_translates_changed_blocks(client):
    sample = probe.probe_split(client, IMG, "png", "f1")
    # mock OCR 은 문장 하나를 돌려주므로 번역 호출까지 간다
    assert set(sample.server) == {"decode", "ocr", "translate"}


def test_error_response_raises(client):
    client.app.state.rate_limiter.limit = 1
    probe.probe_integrated(client, IMG, "png", "f1")
    with pytest.raises(RuntimeError, match="429"):
        probe.probe_integrated(client, IMG, "png", "f2")


def test_summarize_and_table():
    samples = [
        probe.Sample(encode=10, roundtrip=500, server={"ocr": 300, "translate": 100}),
        probe.Sample(encode=20, roundtrip=700, server={"ocr": 400, "translate": 100}),
        probe.Sample(encode=30, roundtrip=900, server={"ocr": 500, "translate": 100}),
    ]
    summary = probe.summarize(samples)
    assert summary["encode"] == (20, 30)
    assert summary["network"] == (200, 300)  # 왕복 - 서버 처리
    assert summary["total"] == (720, 930)
    assert "decode" not in summary  # 값이 없는 단계는 뺀다

    text = probe.table({"integrated": summary})
    assert "| OCR (서버) | 400 | 500 |" in text
    assert "| **합계** | 720 | 930 |" in text


def test_percentile():
    assert probe.percentile([5, 1, 3], 50) == 3
    assert probe.percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 90) == 9


def test_run_flow_sends_warmup_then_each_frame(client):
    images = [IMG, IMG]
    samples = probe.run_flow(client, probe.probe_integrated, images, "png", runs=2)
    assert len(samples) == 4  # 워밍업은 결과에 넣지 않는다


def test_run_flow_waits_rest_of_interval(client):
    waits = []
    probe.run_flow(
        client, probe.probe_integrated, [IMG], "png", runs=3, interval=5.0, sleep=waits.append
    )
    assert len(waits) == 3
    # 남은 시간만 기다린다: 처리 시간이 있으니 간격보다 짧고 0 이상
    assert all(0 <= w < 5.0 for w in waits)


def test_run_flow_no_wait_without_interval(client):
    waits = []
    probe.run_flow(client, probe.probe_integrated, [IMG], "png", runs=2, sleep=waits.append)
    assert waits == []


def test_over_budget():
    samples = [
        probe.Sample(encode=0, roundtrip=1000),
        probe.Sample(encode=100, roundtrip=3500),
    ]
    assert probe.over_budget(samples) == "2프레임, 3초 초과 1회, 최대 3600 ms"


def test_auth_headers_from_env(monkeypatch):
    monkeypatch.delenv("APP_TOKEN", raising=False)
    assert probe.auth_headers() == {}
    monkeypatch.setenv("APP_TOKEN", "t1")
    assert probe.auth_headers() == {"X-App-Token": "t1"}
