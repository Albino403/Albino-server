"""번역 일부 실패 시 문장별 오류 (#35, ERR-03). 실제 API 는 부르지 않는다."""

import asyncio
import io
import json
from types import SimpleNamespace

import deepl
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.core.errors import AppError
from app.main import create_app
from app.services.cache import TranslationCache
from app.services.ocr.base import OcrLine
from app.services.translation.base import TranslationContentError, TranslationOutput
from app.services.translation.deepl_translator import DeepLTranslator
from app.services.translation.openai_translator import OpenAITranslator
from app.services.translation.service import RetryPolicy, translate_with_cache

FAST = RetryPolicy(timeout_seconds=1, max_retries=2, base_delay_seconds=0)


def run(coro):
    return asyncio.run(coro)


class PickyTranslator:
    """묶음에 'BAD' 가 들어 있으면 내용 오류, outage=True 면 공급자 장애."""

    provider = "picky"
    ready = True

    def __init__(self, outage: bool = False) -> None:
        self.outage = outage
        self.calls: list[list[str]] = []

    async def translate(self, texts, source, target, mode, **kw):
        self.calls.append(list(texts))
        if self.outage:
            raise AppError(503, "PROVIDER_UNAVAILABLE", "down")
        if any("BAD" in t for t in texts):
            raise TranslationContentError("expected 3 translations, got 2")
        return [f"KO:{t}" for t in texts]


def translate(translator, texts, cache=None, **kw):
    return run(
        translate_with_cache(
            translator,
            cache if cache is not None else TranslationCache(100),
            texts,
            "en",
            "ko",
            "general",
            FAST,
            **kw,
        )
    )


# ---------- 서비스 ----------


def test_only_failed_sentence_gets_error():
    translator = PickyTranslator()
    results, _ = translate(translator, ["Start", "BAD line", "Options"])
    assert [r.text for r in results] == ["KO:Start", None, "KO:Options"]
    assert [r.error for r in results] == [None, "PROVIDER_UNAVAILABLE", None]
    # 묶음 1번 → 반으로 나눔 ([Start], [BAD line, Options]) → 다시 반 ([BAD line], [Options])
    assert translator.calls[0] == ["Start", "BAD line", "Options"]
    assert ["BAD line"] in translator.calls
    assert len(translator.calls) == 5


def test_content_error_is_not_retried_as_same_batch():
    translator = PickyTranslator()
    translate(translator, ["BAD"])
    assert translator.calls == [["BAD"]]  # 같은 묶음 재시도 없음


def test_failed_sentence_is_not_cached():
    translator, cache = PickyTranslator(), TranslationCache(100)
    translate(translator, ["Start", "BAD line"], cache)
    translator.calls.clear()
    results, _ = translate(translator, ["Start", "BAD line"], cache)
    assert results[0].cached is True
    assert results[1].cached is False and results[1].error == "PROVIDER_UNAVAILABLE"
    assert translator.calls == [["BAD line"]]  # 실패한 문장만 다시 보냄


def test_all_sentences_failing_by_content_returns_errors():
    results, _ = translate(PickyTranslator(), ["BAD 1", "BAD 2"])
    assert [r.text for r in results] == [None, None]
    assert all(r.error == "PROVIDER_UNAVAILABLE" for r in results)


def test_outage_still_fails_whole_request_without_splitting():
    translator = PickyTranslator(outage=True)
    with pytest.raises(AppError) as exc:
        translate(translator, ["Start", "Options", "Quit"])
    assert exc.value.status_code == 503
    # 재시도(같은 묶음 3번)만 하고 나눠 보내지 않는다
    assert translator.calls == [["Start", "Options", "Quit"]] * 3


def test_outage_during_split_fails_whole_request():
    class Flaky(PickyTranslator):
        async def translate(self, texts, source, target, mode, **kw):
            if len(self.calls) >= 1 and "Options" in texts:
                self.calls.append(list(texts))
                raise AppError(504, "TIMEOUT", "slow")
            return await super().translate(texts, source, target, mode, **kw)

    with pytest.raises(AppError) as exc:
        translate(Flaky(), ["BAD", "Options"])
    assert exc.value.code == "TIMEOUT"


def test_learned_terms_from_both_halves_are_kept():
    class Learning(PickyTranslator):
        async def translate_learning_terms(self, texts, source, target, mode, **kw):
            out = await self.translate(texts, source, target, mode)
            return TranslationOutput(out, {t: f"KO:{t}" for t in texts if t.istitle()})

    memory = SimpleNamespace(store={}, get=lambda: {}, add=None)
    memory.add = memory.store.update
    results, _ = translate(Learning(), ["Eldoria", "BAD", "Maren"], memory=memory)
    assert results[1].error == "PROVIDER_UNAVAILABLE"
    assert memory.store == {"Eldoria": "KO:Eldoria", "Maren": "KO:Maren"}


# ---------- 어댑터 ----------


def fake_openai(content: str):
    async def create(**kwargs):
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))], usage=None
        )

    return SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))


@pytest.mark.parametrize(
    "content",
    [json.dumps({"translations": ["하나"]}), "not json", json.dumps({"translations": "x"})],
)
def test_openai_wrong_response_is_content_error(content):
    t = OpenAITranslator("k", "m", client=fake_openai(content))
    with pytest.raises(TranslationContentError):
        run(t.translate(["one", "two"], "en", "ko", "general"))
    assert t.ready is True


class FailingDeepL:
    def __init__(self, exc: Exception) -> None:
        self.exc = exc

    def translate_text(self, *args, **kwargs):
        raise self.exc


def test_deepl_bad_request_is_content_error():
    exc = deepl.DeepLException("bad request", http_status_code=400)
    with pytest.raises(TranslationContentError):
        run(DeepLTranslator("k", client=FailingDeepL(exc)).translate(["a"], "en", "ko", "general"))


def test_deepl_server_error_is_outage():
    exc = deepl.DeepLException("server error", http_status_code=503)
    with pytest.raises(AppError) as info:
        run(DeepLTranslator("k", client=FailingDeepL(exc)).translate(["a"], "en", "ko", "general"))
    assert not isinstance(info.value, TranslationContentError)


# ---------- API ----------


def test_translations_endpoint_returns_200_with_item_error():
    with TestClient(create_app()) as client:
        client.app.state.translator = PickyTranslator()
        res = client.post(
            "/api/v1/translations",
            json={
                "requestId": "r1",
                "sourceLanguage": "en",
                "targetLanguage": "ko",
                "items": [
                    {"id": "a", "text": "Start"},
                    {"id": "b", "text": "BAD line"},
                    {"id": "c", "text": "Options"},
                ],
            },
        )
    assert res.status_code == 200
    items = res.json()["items"]
    assert [i["translatedText"] for i in items] == ["KO:Start", None, "KO:Options"]
    assert [i["error"] for i in items] == [None, "PROVIDER_UNAVAILABLE", None]


class TwoLineOcr:
    name = "two"
    ready = True

    def recognize(self, image):
        return [
            OcrLine(text="Start", confidence=0.9, bbox=(10, 10, 100, 20)),
            OcrLine(text="BAD line", confidence=0.9, bbox=(10, 50, 100, 20)),
        ]


def test_screen_translations_block_error():
    buf = io.BytesIO()
    Image.new("RGB", (200, 100)).save(buf, format="PNG")
    with TestClient(create_app()) as client:
        client.app.state.translator = PickyTranslator()
        client.app.state.ocr_engine = TwoLineOcr()
        res = client.post(
            "/api/v1/screen-translations",
            files={"image": ("f.png", buf.getvalue(), "image/png")},
            data={"frameId": "f1", "targetLanguage": "ko"},
        )
    assert res.status_code == 200
    blocks = res.json()["blocks"]
    assert [(b["translatedText"], b["error"]) for b in blocks] == [
        ("KO:Start", None),
        (None, "PROVIDER_UNAVAILABLE"),
    ]


def test_audio_final_with_failed_translation_sends_error_and_original():
    import math
    import struct

    tone = b"".join(
        struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / 16000))) for i in range(8000)
    )
    with TestClient(create_app()) as client:
        client.app.state.translator = PickyTranslator()
        client.app.state.speech_recognizer = SimpleNamespace(
            name="fake", ready=True, transcribe=lambda pcm, rate, lang: "BAD line"
        )
        with client.websocket_connect("/api/v1/audio-stream") as ws:
            ws.send_json({"type": "start", "targetLanguage": "ko"})
            ws.send_bytes(tone)  # 0.5초 말
            ws.send_bytes(b"\x00\x00" * 16000)  # 1초 무음
            error, final = ws.receive_json(), ws.receive_json()
    assert error["type"] == "error" and error["segmentId"] == 1
    assert error["error"]["code"] == "PROVIDER_UNAVAILABLE"
    assert final["type"] == "final"
    assert (final["text"], final["translatedText"]) == ("BAD line", None)
