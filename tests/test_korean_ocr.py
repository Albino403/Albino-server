"""번역 언어가 일본어면 한국어 인식 엔진으로 읽기 (#139). 실제 PaddleOCR 은 쓰지 않는다."""

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.services import ocr as ocr_module
from app.services.ocr import create_korean_ocr_engine
from app.services.ocr.base import OcrLine
from app.services.screen import ScreenServices


class FakeOcr:
    ready = True
    supports_partial = False

    def __init__(self, name: str, text: str) -> None:
        self.name = name
        self.text = text
        self.calls = 0

    def recognize(self, image):
        self.calls += 1
        return [OcrLine(text=self.text, confidence=0.9, bbox=(0, 0, 80, 20))]


class Recording:
    provider = "recording"
    ready = True

    def __init__(self) -> None:
        self.calls: list[tuple[list[str], str, str]] = []

    async def translate(self, texts, source_language, target_language, mode, **kw):
        self.calls.append((texts, source_language, target_language))
        return [f"{target_language}:{t}" for t in texts]


@pytest.fixture
def client():
    with TestClient(create_app()) as c:
        c.app.state.ocr_engine = FakeOcr("default", "はじめる")
        c.app.state.korean_ocr_engine = FakeOcr("korean", "새 게임")
        c.app.state.translator = Recording()
        yield c


def post(client, png_bytes, target, session=None):
    data = {"frameId": "f1", "targetLanguage": target, "sourceLanguage": "auto"}
    if session:
        data["sessionId"] = session
    res = client.post(
        "/api/v1/screen-translations",
        files={"image": ("f.png", png_bytes, "image/png")},
        data=data,
    )
    assert res.status_code == 200
    return [(b["text"], b["translatedText"], b["language"]) for b in res.json()["blocks"]]


def test_japanese_target_reads_with_korean_engine(client, png_bytes):
    assert post(client, png_bytes, "ja") == [("새 게임", "ja:새 게임", "ko")]
    assert client.app.state.translator.calls == [(["새 게임"], "ko", "ja")]
    assert client.app.state.ocr_engine.calls == 0


def test_korean_target_reads_with_default_engine(client, png_bytes):
    assert post(client, png_bytes, "ko") == [("はじめる", "ko:はじめる", "ja")]
    assert client.app.state.korean_ocr_engine.calls == 0


def test_without_korean_engine_default_is_used(client, png_bytes):
    client.app.state.korean_ocr_engine = None
    post(client, png_bytes, "ja")
    assert client.app.state.ocr_engine.calls == 1


def test_switching_target_in_a_session_reads_again(client, png_bytes):
    # 같은 화면이어도 엔진이 바뀌면 직전 결과를 재사용하지 않는다
    assert post(client, png_bytes, "ko", session="s1")[0][0] == "はじめる"
    assert post(client, png_bytes, "ja", session="s1")[0][0] == "새 게임"
    assert post(client, png_bytes, "ko", session="s1")[0][0] == "はじめる"
    assert client.app.state.ocr_engine.calls == 1  # 세 번째는 같은 화면이라 건너뜀


def test_stream_uses_korean_engine_for_japanese(client, png_bytes):
    with client.websocket_connect("/api/v1/stream") as ws:
        ws.send_json({"type": "start", "targetLanguage": "ja", "sourceLanguage": "auto"})
        ws.send_json({"type": "frame", "frameId": "f1"})
        ws.send_bytes(png_bytes)
        result = ws.receive_json()
    assert [b["text"] for b in result["blocks"]] == ["새 게임"]


def test_ocr_for_picks_engine_and_session_key():
    default, korean = FakeOcr("d", ""), FakeOcr("k", "")
    svc = ScreenServices(Settings(), default, None, None, None, korean_engine=korean)
    assert svc.ocr_for("ko", "s1") == (default, "s1")
    assert svc.ocr_for("ja", "s1") == (korean, "s1#ko-ocr")
    assert svc.ocr_for("ja", None) == (korean, None)


@pytest.mark.parametrize(
    "settings",
    [
        Settings(mock_mode=True),
        Settings(mock_mode=False, ocr_engine="mock"),
        Settings(mock_mode=False, ocr_engine="paddleocr", ocr_korean_rec_model=""),
    ],
)
def test_korean_engine_is_off(settings):
    assert create_korean_ocr_engine(settings) is None


def test_korean_engine_load_failure_falls_back(monkeypatch):
    def broken(settings, rec_model=None):
        raise RuntimeError("model download failed")

    monkeypatch.setattr(ocr_module, "create_ocr_engine", broken)
    settings = Settings(mock_mode=False, ocr_engine="paddleocr")
    assert create_korean_ocr_engine(settings) is None


def test_korean_engine_uses_korean_rec_model(monkeypatch):
    seen = []

    def fake(settings, rec_model=None):
        seen.append(rec_model)
        return FakeOcr("k", "")

    monkeypatch.setattr(ocr_module, "create_ocr_engine", fake)
    settings = Settings(mock_mode=False, ocr_engine="paddleocr")
    assert create_korean_ocr_engine(settings) is not None
    assert seen == ["korean_PP-OCRv5_mobile_rec"]
