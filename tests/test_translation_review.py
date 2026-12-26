"""scripts/translation_review.py: 화면별 원문 → 번역 모으기 (#9). 서버는 가짜 전송으로 대신한다."""

import importlib.util
import json
import sys
from pathlib import Path

import httpx
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location(
    "translation_review", ROOT / "scripts" / "translation_review.py"
)
review = importlib.util.module_from_spec(spec)
sys.modules["translation_review"] = review  # dataclass 가 모듈을 찾을 수 있게
spec.loader.exec_module(review)


def fake_server(request: httpx.Request) -> httpx.Response:
    assert request.url.path == "/api/v1/screen-translations"
    body = {
        "frameId": "x",
        "blocks": [
            {"text": "Start | Game", "translatedText": "게임 시작", "error": None},
            {"text": "Quit", "translatedText": None, "error": "TIMEOUT"},
        ],
        "timings": {"ocrMs": 500, "translateMs": 300, "totalMs": 820},
    }
    return httpx.Response(200, json=body)


def test_review_collects_pairs_and_reports(tmp_path):
    Image.new("RGB", (64, 32)).save(tmp_path / "menu_01.png")
    labels = {
        "menu_01.png": {"kind": "menu", "texts": ["Start Game"]},
        "missing.png": {"kind": "menu", "texts": ["Gone"]},  # 파일 없으면 건너뜀
    }
    (tmp_path / "labels.json").write_text(json.dumps(labels), encoding="utf-8")

    transport = httpx.MockTransport(fake_server)
    with httpx.Client(base_url="http://test", transport=transport) as client:
        screens = review.review(client, tmp_path)

    assert [s.name for s in screens] == ["menu_01.png"]
    assert screens[0].pairs == [("Start | Game", "게임 시작", None), ("Quit", "", "TIMEOUT")]

    text = review.report(screens)
    assert "| menu_01.png | Start \\| Game | 게임 시작 |  |" in text  # 표 구분자는 이스케이프
    assert "| menu_01.png | Quit |  | TIMEOUT |" in text
    assert "| totalMs | 820 | 820 |" in text
    assert "문장 2개 · 원문 16자" in text
