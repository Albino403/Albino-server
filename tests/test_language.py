"""원본 언어 판별과 sourceLanguage=auto (#14, OCR-06)."""

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.language import UNKNOWN, detect_language
from app.services.ocr.base import OcrLine


@pytest.mark.parametrize(
    ("text", "lang"),
    [
        ("New Game", "en"),
        ("Café crème", "en"),  # 라틴 계열은 구분하지 않음
        ("HP Potion x3", "en"),
        ("새 게임", "ko"),
        ("Lv.3 전사", "ko"),  # 같은 수면 라틴이 아닌 쪽
        ("はじめる", "ja"),
        ("日本語を話す", "ja"),  # 한자가 섞여도 가나가 있으면 일본어
        ("新游戏", "zh"),
        ("Новая игра", "ru"),
        ("123 / 456", UNKNOWN),
        ("", UNKNOWN),
    ],
)
def test_detect_language(text, lang):
    assert detect_language(text) == lang


class MixedOcr:
    name = "mixed"
    ready = True

    def recognize(self, image):
        return [
            OcrLine(text="Start", confidence=0.9, bbox=(0, 0, 50, 20)),
            OcrLine(text="설정", confidence=0.9, bbox=(0, 30, 50, 20)),
            OcrLine(text="はじめる", confidence=0.9, bbox=(0, 60, 50, 20)),
        ]


class RecordingTranslator:
    provider = "recording"
    ready = True

    def __init__(self) -> None:
        self.calls: list[tuple[list[str], str]] = []

    async def translate(self, texts, source_language, target_language, mode, **kw):
        self.calls.append((texts, source_language))
        return [f"KO:{t}" for t in texts]


@pytest.fixture
def client():
    with TestClient(create_app()) as c:
        c.app.state.ocr_engine = MixedOcr()
        c.app.state.translator = RecordingTranslator()
        yield c


def test_ocr_blocks_have_language(client, png_bytes):
    res = client.post(
        "/api/v1/ocr",
        files={"image": ("f.png", png_bytes, "image/png")},
        data={"frameId": "f1"},
    )
    assert [b["language"] for b in res.json()["blocks"]] == ["en", "ko", "ja"]


def test_screen_auto_translates_only_supported_language(client, png_bytes):
    res = client.post(
        "/api/v1/screen-translations",
        files={"image": ("f.png", png_bytes, "image/png")},
        data={"frameId": "f1", "targetLanguage": "ko", "sourceLanguage": "auto"},
    )
    assert res.status_code == 200
    blocks = {b["text"]: (b["translatedText"], b["language"]) for b in res.json()["blocks"]}
    assert blocks == {
        "Start": ("KO:Start", "en"),
        "설정": (None, "ko"),  # 이미 목표 언어 → 원문 유지
        "はじめる": (None, "ja"),  # 지원하지 않는 언어
    }
    assert client.app.state.translator.calls == [(["Start"], "en")]


def test_screen_explicit_source_translates_everything(client, png_bytes):
    # 기존 동작: sourceLanguage=en 이면 판별과 상관없이 모두 번역기로 보낸다
    client.post(
        "/api/v1/screen-translations",
        files={"image": ("f.png", png_bytes, "image/png")},
        data={"frameId": "f1", "targetLanguage": "ko"},
    )
    assert client.app.state.translator.calls == [(["Start", "설정", "はじめる"], "en")]


def test_translations_auto_items(client):
    res = client.post(
        "/api/v1/translations",
        json={
            "requestId": "r1",
            "sourceLanguage": "auto",
            "targetLanguage": "ko",
            "items": [
                {"id": "1", "text": "New Game"},
                {"id": "2", "text": "새 게임"},
                {"id": "3", "text": "新游戏"},
            ],
        },
    )
    assert res.status_code == 200
    items = {i["id"]: (i["translatedText"], i["error"]) for i in res.json()["items"]}
    assert items == {
        "1": ("KO:New Game", None),
        "2": (None, None),
        "3": (None, "UNSUPPORTED_LANGUAGE"),
    }


def test_auto_is_not_a_target_language(client):
    res = client.post(
        "/api/v1/translations",
        json={
            "requestId": "r1",
            "sourceLanguage": "en",
            "targetLanguage": "auto",
            "items": [{"id": "1", "text": "Hi"}],
        },
    )
    assert res.json()["error"]["code"] == "UNSUPPORTED_LANGUAGE"


def test_stream_accepts_auto(client, png_bytes):
    with client.websocket_connect("/api/v1/stream") as ws:
        ws.send_json({"type": "start", "targetLanguage": "ko", "sourceLanguage": "auto"})
        ws.send_json({"type": "frame", "frameId": "f1"})
        ws.send_bytes(png_bytes)
        result = ws.receive_json()
    assert result["type"] == "result"
    assert [b["translatedText"] for b in result["blocks"]] == ["KO:Start", None, None]
