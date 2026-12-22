"""API 명세서 오류 표의 코드가 정해진 형식으로 나오는지 (ERR-02~04).

400 INVALID_REQUEST·UNSUPPORTED_LANGUAGE, 415, 422 는 test_api.py 에 있다.
"""

import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.errors import AppError
from app.main import create_app
from app.services.ocr.base import OcrLine, UnavailableOcrEngine
from app.services.rate_limit import RateLimiter

API = "/api/v1"


def make_client(raise_server_exceptions: bool = True, **settings) -> TestClient:
    app = create_app()
    if settings:
        overridden = get_settings().model_copy(update=settings)
        app.dependency_overrides[get_settings] = lambda: overridden
    return TestClient(app, raise_server_exceptions=raise_server_exceptions)


def assert_error(res, status: int, code: str) -> dict:
    assert res.status_code == status
    body = res.json()
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message"}
    assert body["error"]["code"] == code
    return body["error"]


def post_ocr(client: TestClient, png: bytes, mime: str = "image/png"):
    return client.post(f"{API}/ocr", files={"image": ("f.png", png, mime)}, data={"frameId": "f1"})


def post_screen(client: TestClient, png: bytes):
    return client.post(
        f"{API}/screen-translations",
        files={"image": ("f.png", png, "image/png")},
        data={"frameId": "f1", "targetLanguage": "ko"},
    )


def translation_body(n: int = 1, text: str = "Hello") -> dict:
    return {
        "requestId": "r1",
        "sourceLanguage": "en",
        "targetLanguage": "ko",
        "items": [{"id": f"b{i}", "text": text} for i in range(n)],
    }


class SlowOcr:
    name = "slow"
    ready = True

    def recognize(self, image):
        time.sleep(0.3)
        return []


class BrokenOcr:
    name = "broken"
    ready = True

    def recognize(self, image):
        raise RuntimeError("boom")


class HangingTranslator:
    provider = "hanging"
    ready = True

    async def translate(self, texts, source_language, target_language, mode):
        await asyncio.Event().wait()


class DownTranslator:
    provider = "down"
    ready = True

    def __init__(self) -> None:
        self.calls = 0

    async def translate(self, texts, source_language, target_language, mode):
        self.calls += 1
        raise AppError(503, "PROVIDER_UNAVAILABLE", "provider is down")


class RecordingTranslator:
    provider = "recording"
    ready = True

    def __init__(self) -> None:
        self.sent: list[str] = []

    async def translate(self, texts, source_language, target_language, mode):
        self.sent.extend(texts)
        return texts


class MixedConfidenceOcr:
    name = "mixed"
    ready = True

    def recognize(self, image):
        return [
            OcrLine(text="Clear text", confidence=0.95, bbox=(0, 0, 100, 20)),
            OcrLine(text="Bl#rry", confidence=0.2, bbox=(0, 30, 100, 20)),
        ]


# --- 413 PAYLOAD_TOO_LARGE ---


def test_image_too_large(png_bytes):
    with make_client(max_image_bytes=100) as client:
        assert_error(post_ocr(client, png_bytes), 413, "PAYLOAD_TOO_LARGE")


def test_too_many_translation_items():
    with make_client() as client:
        res = client.post(f"{API}/translations", json=translation_body(n=51))
        assert_error(res, 413, "PAYLOAD_TOO_LARGE")


def test_translation_text_too_long():
    with make_client() as client:
        res = client.post(f"{API}/translations", json=translation_body(text="a" * 1001))
        assert_error(res, 413, "PAYLOAD_TOO_LARGE")


def test_empty_items_is_still_invalid_request():
    with make_client() as client:
        res = client.post(f"{API}/translations", json=translation_body(n=0))
        assert_error(res, 400, "INVALID_REQUEST")


# --- 429 RATE_LIMITED ---


def test_rate_limited_after_limit(png_bytes):
    with make_client() as client:
        client.app.state.rate_limiter = RateLimiter(2)
        assert post_ocr(client, png_bytes).status_code == 200
        assert client.post(f"{API}/translations", json=translation_body()).status_code == 200

        res = post_ocr(client, png_bytes)
        assert_error(res, 429, "RATE_LIMITED")
        assert int(res.headers["Retry-After"]) >= 1
        # 상태 확인은 제한하지 않는다
        assert client.get(f"{API}/health").status_code == 200


def test_rate_limit_zero_means_unlimited():
    with make_client() as client:
        client.app.state.rate_limiter = RateLimiter(0)
        for _ in range(5):
            assert client.post(f"{API}/translations", json=translation_body()).status_code == 200


# --- 500 INTERNAL_ERROR ---


def test_unexpected_error_is_internal_error(png_bytes):
    with make_client(raise_server_exceptions=False) as client:
        client.app.state.ocr_engine = BrokenOcr()
        error = assert_error(post_ocr(client, png_bytes), 500, "INTERNAL_ERROR")
        # 내부 예외 내용을 밖으로 내보내지 않는다
        assert "boom" not in error["message"]


# --- 503 ---


def test_ocr_unavailable(png_bytes):
    with make_client() as client:
        client.app.state.ocr_engine = UnavailableOcrEngine("paddleocr")
        assert_error(post_ocr(client, png_bytes), 503, "OCR_UNAVAILABLE")


def test_translator_down_is_retried_then_503():
    with make_client(translation_retry_base_seconds=0) as client:
        translator = DownTranslator()
        client.app.state.translator = translator
        res = client.post(f"{API}/translations", json=translation_body())
        assert_error(res, 503, "PROVIDER_UNAVAILABLE")
        assert translator.calls == 2  # 첫 호출 + 재시도 1회


# --- 504 TIMEOUT ---


def test_ocr_timeout(png_bytes):
    with make_client(ocr_timeout_seconds=0.05) as client:
        client.app.state.ocr_engine = SlowOcr()
        assert_error(post_ocr(client, png_bytes), 504, "TIMEOUT")


def test_translation_timeout():
    with make_client(translation_timeout_seconds=0.05, translation_max_retries=0) as client:
        client.app.state.translator = HangingTranslator()
        res = client.post(f"{API}/translations", json=translation_body())
        assert_error(res, 504, "TIMEOUT")


def test_screen_translation_timeout_keeps_original(png_bytes):
    """화면 번역은 504 대신 OCR 결과를 주고 번역만 비운다 (#64)."""
    with make_client(translation_timeout_seconds=0.05, translation_max_retries=0) as client:
        client.app.state.translator = HangingTranslator()
        res = post_screen(client, png_bytes)
        assert res.status_code == 200
        block = res.json()["blocks"][0]
        assert block["text"]
        assert block["bbox"]
        assert (block["translatedText"], block["error"]) == (None, "TIMEOUT")


# --- ERR-02 저신뢰 결과는 번역하지 않는다 ---


@pytest.mark.parametrize("min_confidence", [None, "0.5"])
def test_low_confidence_blocks_are_not_translated(png_bytes, min_confidence):
    with make_client() as client:
        translator = RecordingTranslator()
        client.app.state.ocr_engine = MixedConfidenceOcr()
        client.app.state.translator = translator
        data = {"frameId": "f1", "targetLanguage": "ko"}
        if min_confidence:
            data["minConfidence"] = min_confidence
        res = client.post(
            f"{API}/screen-translations",
            files={"image": ("f.png", png_bytes, "image/png")},
            data=data,
        )
        assert res.status_code == 200
        assert [b["text"] for b in res.json()["blocks"]] == ["Clear text"]
        assert translator.sent == ["Clear text"]
