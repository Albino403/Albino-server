"""중복 프레임 생략(OCR-05), 바뀐 문장 표시(OCR-04), 세션 삭제(NFR-07) API 테스트."""

import io
import logging

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import create_app
from app.services.ocr.base import OcrLine

API = "/api/v1"


class ScriptedOcr:
    """호출할 때마다 정해 둔 문장 목록을 차례로 돌려주는 가짜 엔진. 호출 횟수를 센다."""

    name = "scripted"
    ready = True

    def __init__(self, frames: list[list[str]]) -> None:
        self.frames = frames
        self.calls = 0

    def recognize(self, image: Image.Image) -> list[OcrLine]:
        texts = self.frames[min(self.calls, len(self.frames) - 1)]
        self.calls += 1
        return [
            OcrLine(text=t, confidence=0.95, bbox=(10, 10 + 40 * i, 200, 30))
            for i, t in enumerate(texts)
        ]


class CountingTranslator:
    provider = "counting"
    ready = True

    def __init__(self) -> None:
        self.sent: list[str] = []
        self.contexts: list[list[str] | None] = []

    async def translate(
        self,
        texts: list[str],
        source_language: str,
        target_language: str,
        mode: str,
        context: list[str] | None = None,
    ) -> list[str]:
        self.sent.extend(texts)
        self.contexts.append(context)
        return [f"[ko] {t}" for t in texts]


def make_png(color: str) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (640, 360), color).save(buf, format="PNG")
    return buf.getvalue()


WHITE = make_png("white")
BLACK = make_png("black")


@pytest.fixture
def ocr() -> ScriptedOcr:
    return ScriptedOcr([["Hello", "Start"], ["Hello", "Options"]])


@pytest.fixture
def translator() -> CountingTranslator:
    return CountingTranslator()


@pytest.fixture
def client(ocr, translator) -> TestClient:
    with TestClient(create_app()) as c:
        c.app.state.ocr_engine = ocr
        c.app.state.translator = translator
        yield c


def post_ocr(client: TestClient, png: bytes, frame_id: str, session_id: str | None = "s1"):
    data = {"frameId": frame_id}
    if session_id:
        data["sessionId"] = session_id
    res = client.post(f"{API}/ocr", files={"image": ("f.png", png, "image/png")}, data=data)
    assert res.status_code == 200
    return res.json()


def post_screen(client: TestClient, png: bytes, frame_id: str, session_id: str = "s1"):
    res = client.post(
        f"{API}/screen-translations",
        files={"image": ("f.png", png, "image/png")},
        data={"frameId": frame_id, "sessionId": session_id, "targetLanguage": "ko"},
    )
    assert res.status_code == 200
    return res.json()


def test_ocr_same_frame_is_skipped(client, ocr):
    first = post_ocr(client, WHITE, "f1")
    second = post_ocr(client, WHITE, "f2")

    assert first["skipped"] is False
    assert [b["text"] for b in first["blocks"]] == ["Hello", "Start"]
    assert second["frameId"] == "f2"
    assert second["skipped"] is True
    assert second["blocks"] == []
    assert (second["imageWidth"], second["imageHeight"]) == (640, 360)
    assert second["timings"] == {"decodeMs": 0, "ocrMs": 0}
    assert ocr.calls == 1


def test_ocr_marks_only_new_texts_changed(client):
    first = post_ocr(client, WHITE, "f1")
    second = post_ocr(client, BLACK, "f2")

    assert all(b["changed"] for b in first["blocks"])
    assert second["skipped"] is False
    assert {b["text"]: b["changed"] for b in second["blocks"]} == {
        "Hello": False,
        "Options": True,
    }


def test_ocr_without_session_never_skips(client, ocr):
    post_ocr(client, WHITE, "f1", session_id=None)
    again = post_ocr(client, WHITE, "f2", session_id=None)

    assert again["skipped"] is False
    assert all(b["changed"] for b in again["blocks"])
    assert ocr.calls == 2


def test_sessions_are_independent(client, ocr):
    post_ocr(client, WHITE, "f1", session_id="a")
    other = post_ocr(client, WHITE, "f1", session_id="b")

    assert other["skipped"] is False
    assert ocr.calls == 2


def test_delete_session_resets_state(client, ocr):
    post_ocr(client, WHITE, "f1")
    assert client.delete(f"{API}/sessions/s1").status_code == 204

    after = post_ocr(client, WHITE, "f2")
    assert after["skipped"] is False
    assert all(b["changed"] for b in after["blocks"])
    assert ocr.calls == 2


def test_screen_translations_skipped_returns_cached_blocks(client, ocr, translator):
    first = post_screen(client, WHITE, "f1")
    second = post_screen(client, WHITE, "f2")

    assert first["skipped"] is False
    assert second["skipped"] is True
    assert [(b["text"], b["translatedText"]) for b in second["blocks"]] == [
        ("Hello", "[ko] Hello"),
        ("Start", "[ko] Start"),
    ]
    assert all(b["changed"] is False and b["cached"] is True for b in second["blocks"])
    assert second["blocks"][0]["bbox"] == first["blocks"][0]["bbox"]
    # 두 번째 요청은 OCR 도 번역기도 부르지 않는다
    assert ocr.calls == 1
    assert translator.sent == ["Hello", "Start"]


def test_screen_translations_sends_only_new_texts(client, translator):
    post_screen(client, WHITE, "f1")
    second = post_screen(client, BLACK, "f2")

    assert {b["text"]: (b["changed"], b["cached"]) for b in second["blocks"]} == {
        "Hello": (False, True),
        "Options": (True, False),
    }
    assert translator.sent == ["Hello", "Start", "Options"]
    # 두 번째 화면에서 사라진 "Start" 가 번역 문맥으로 넘어간다 (TRN-04)
    assert translator.contexts == [None, ["Start"]]


def test_logs_skip_and_cache_hits(client, caplog):
    caplog.set_level(logging.INFO, logger="albino")
    post_screen(client, WHITE, "f1")
    post_screen(client, WHITE, "f2")

    messages = [r.getMessage() for r in caplog.records]
    assert any("ocr skipped" in m for m in messages)
    assert any("2 cache hits, 0 sent" in m for m in messages)
    # 화면 문장 원문은 로그에 남기지 않는다
    assert not any("Hello" in m for m in messages)
