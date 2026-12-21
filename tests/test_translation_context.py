"""문맥·분야별 번역 (#12, TRN-04·06). 실제 API 는 부르지 않는다."""

import asyncio
import json
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.main import create_app
from app.services.cache import TranslationCache
from app.services.translation.deepl_translator import DeepLTranslator, build_context
from app.services.translation.openai_translator import OpenAITranslator, context_messages
from app.services.translation.service import (
    MAX_CONTEXT_CHARS,
    MAX_CONTEXT_LINES,
    translate_with_cache,
    trim_context,
)


def run(coro):
    return asyncio.run(coro)


class RecordingTranslator:
    provider = "recording"
    ready = True

    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def translate(self, texts, source_language, target_language, mode, context=None):
        self.calls.append({"texts": texts, "mode": mode, "context": context})
        return [f"[{mode}] {t}" for t in texts]


# ---------- 문맥 자르기 ----------


def test_trim_context_keeps_recent_lines():
    lines = [f"line {i}" for i in range(10)]
    assert trim_context(lines) == lines[-MAX_CONTEXT_LINES:]


def test_trim_context_drops_blank_and_limits_chars():
    long = "x" * (MAX_CONTEXT_CHARS - 5)
    assert trim_context(["", "  ", "old", long, "new"]) == [long, "new"]
    assert trim_context(None) == []


# ---------- 서비스 ----------


def test_context_is_passed_but_not_part_of_cache_key():
    translator, cache = RecordingTranslator(), TranslationCache(100)
    run(translate_with_cache(translator, cache, ["Hi"], "en", "ko", "game", context=["Before"]))
    results, _ = run(
        translate_with_cache(translator, cache, ["Hi"], "en", "ko", "game", context=["Other"])
    )
    assert translator.calls == [{"texts": ["Hi"], "mode": "game", "context": ["Before"]}]
    assert results[0].cached is True


def test_mode_is_part_of_cache_key():
    translator, cache = RecordingTranslator(), TranslationCache(100)
    run(translate_with_cache(translator, cache, ["Hi"], "en", "ko", "game"))
    results, _ = run(translate_with_cache(translator, cache, ["Hi"], "en", "ko", "education"))
    assert results[0].text == "[education] Hi"
    assert len(translator.calls) == 2


def test_no_context_means_no_context_argument():
    translator = RecordingTranslator()
    run(translate_with_cache(translator, TranslationCache(10), ["Hi"], "en", "ko", "general"))
    assert translator.calls[0]["context"] is None


# ---------- OpenAI ----------


def test_openai_sends_context_as_separate_message():
    captured = {}

    async def create(**kwargs):
        captured.update(kwargs)
        content = json.dumps({"translations": ["안녕"]})
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))], usage=None
        )

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    translator = OpenAITranslator("k", "m", client=client)
    run(translator.translate(["Hello"], "en", "ko", "game", context=["Who are you?"]))

    messages = captured["messages"]
    assert [m["role"] for m in messages] == ["system", "system", "user"]
    assert "video game" in messages[0]["content"]
    assert "Who are you?" in messages[1]["content"]
    assert json.loads(messages[2]["content"]) == ["Hello"]  # 번역 대상에는 문맥이 섞이지 않음


def test_openai_context_messages_empty():
    assert context_messages(None) == []
    assert context_messages([]) == []


# ---------- DeepL ----------


class FakeDeepL:
    def __init__(self) -> None:
        self.context = "unset"

    def translate_text(self, text, source_lang=None, target_lang=None, context=None):
        self.context = context
        return [SimpleNamespace(text=f"KO:{t}", billed_characters=0) for t in text]


def test_deepl_context_has_mode_hint_and_previous_lines():
    fake = FakeDeepL()
    run(DeepLTranslator("k", client=fake).translate(["Hi"], "en", "ko", "game", ["Before"]))
    assert fake.context == "Text from a video game menu, sign, or character dialogue.\nBefore"


def test_deepl_general_without_context_sends_none():
    fake = FakeDeepL()
    run(DeepLTranslator("k", client=fake).translate(["Hi"], "en", "ko", "general"))
    assert fake.context is None
    assert build_context("education", None) == "Text from educational material."


# ---------- API ----------


def test_translations_endpoint_passes_context_and_mode():
    translator = RecordingTranslator()
    with TestClient(create_app()) as client:
        client.app.state.translator = translator
        res = client.post(
            "/api/v1/translations",
            json={
                "requestId": "r1",
                "sourceLanguage": "en",
                "targetLanguage": "ko",
                "mode": "education",
                "items": [{"id": "b1", "text": "Photosynthesis"}],
                "context": ["Chapter 3", "Plants"],
            },
        )
    assert res.status_code == 200
    assert res.json()["items"][0]["translatedText"] == "[education] Photosynthesis"
    assert translator.calls[0]["context"] == ["Chapter 3", "Plants"]
