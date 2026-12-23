"""scripts/demo_check.py: 시연 전 점검 (#9). TestClient(mock 모드)로 확인한다."""

import importlib.util
import sys
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "scripts" / "demo_check.py"
spec = importlib.util.spec_from_file_location("demo_check", PATH)
demo = importlib.util.module_from_spec(spec)
sys.modules["demo_check"] = demo  # dataclass 가 모듈을 찾을 수 있게
spec.loader.exec_module(demo)


def by_name(checks):
    return {c.name: c for c in checks}


def test_mock_server_fails_without_allow_mock(client):
    checks = by_name(demo.run_checks(client, allow_mock=False, runs=1))
    assert checks["서버 상태 /health"].status == "fail"


def test_mock_server_checks(client):
    checks = by_name(demo.run_checks(client, allow_mock=True, runs=1))
    assert checks["서버 상태 /health"].status == "warn"
    assert checks["테스트 이미지 영어·좌표"].status == "warn"  # mock OCR
    assert checks["같은 화면 반복 시 OCR·번역 생략"].status == "pass"
    assert checks["저신뢰 결과 제외"].status == "pass"
    assert checks["오류 응답 형식"].status == "pass"
    assert checks["OCR+번역 3초 이내 (NFR-01)"].status == "pass"
    assert checks["한국어 번역"].status == "pass"  # mock 번역은 한국어 고정 응답


def test_no_keys_in_repo():
    assert demo.check_no_keys_in_repo().status in {"pass", "warn"}


def test_iou():
    a = {"x": 0, "y": 0, "width": 10, "height": 10}
    assert demo.iou(a, a) == 1.0
    assert demo.iou(a, {"x": 20, "y": 20, "width": 5, "height": 5}) == 0.0


def test_auth_headers_from_env(monkeypatch):
    monkeypatch.delenv("APP_TOKEN", raising=False)
    assert demo.auth_headers() == {}
    monkeypatch.setenv("APP_TOKEN", "t1")
    assert demo.auth_headers() == {"X-App-Token": "t1"}
