"""DeepL / OpenAI 번역기 어댑터 테스트. 실제 API 는 호출하지 않고 가짜 클라이언트를 쓴다."""

import asyncio
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import deepl
import httpx
import openai
import pytest

from app.core.errors import AppError
from app.services.translation.deepl_translator import DeepLTranslator
from app.services.translation.openai_translator import OpenAITranslator, build_instructions


def run(coro):
    return asyncio.run(coro)


# ---------- DeepL ----------


class FakeDeepL:
    def __init__(self, error: Exception | None = None):
        self.calls = []
        self.error = error

    def translate_text(self, text, source_lang=None, target_lang=None, context=None):
        self.calls.append((list(text), source_lang, target_lang))
        if self.error:
            raise self.error
        return [SimpleNamespace(text=f"KO:{t}", billed_characters=len(t)) for t in text]


def test_deepl_batches_in_one_request_and_keeps_order():
    fake = FakeDeepL()
    translator = DeepLTranslator("key", client=fake)
    out = run(translator.translate(["New Game", "ITEM SHOP"], "en", "ko", "general"))
    assert out == ["KO:New Game", "KO:ITEM SHOP"]
    assert fake.calls == [(["New Game", "ITEM SHOP"], "EN", "KO")]
    assert translator.last_usage == {"billed_characters": 17}


def test_deepl_empty_input_skips_request():
    fake = FakeDeepL()
    assert run(DeepLTranslator("key", client=fake).translate([], "en", "ko", "general")) == []
    assert fake.calls == []


def test_deepl_error_becomes_503():
    translator = DeepLTranslator("key", client=FakeDeepL(error=deepl.DeepLException("quota")))
    with pytest.raises(AppError) as exc:
        run(translator.translate(["hi"], "en", "ko", "general"))
    assert (exc.value.status_code, exc.value.code) == (503, "PROVIDER_UNAVAILABLE")


def test_deepl_translates_to_japanese():
    fake = FakeDeepL()
    run(DeepLTranslator("key", client=fake).translate(["Start"], "en", "ja", "general"))
    assert fake.calls == [(["Start"], "EN", "JA")]


@pytest.mark.parametrize(("source", "sent"), [("ja", "JA"), ("zh", "ZH"), ("fr", "FR")])
def test_deepl_maps_source_language(source, sent):
    fake = FakeDeepL()
    run(DeepLTranslator("key", client=fake).translate(["x"], source, "ko", "general"))
    assert fake.calls == [(["x"], sent, "KO")]


def test_deepl_auto_source_lets_deepl_detect():
    # 원본 언어를 비워 보내면 DeepL 이 문장마다 판별한다 (#131)
    fake = FakeDeepL()
    run(DeepLTranslator("key", client=fake).translate(["Nouvelle partie"], "auto", "ko", "general"))
    assert fake.calls == [(["Nouvelle partie"], None, "KO")]


# ---------- OpenAI ----------


class FakeCompletions:
    def __init__(self, content: str | None = None, error: Exception | None = None):
        self.content = content
        self.error = error
        self.kwargs = None

    async def create(self, **kwargs):
        self.kwargs = kwargs
        if self.error:
            raise self.error
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=self.content))],
            usage=SimpleNamespace(prompt_tokens=120, completion_tokens=30),
        )


def fake_openai(content=None, error=None):
    completions = FakeCompletions(content, error)
    return SimpleNamespace(chat=SimpleNamespace(completions=completions)), completions


def test_openai_sends_json_array_and_parses_result():
    client, completions = fake_openai(json.dumps({"translations": ["새 게임", "아이템 상점"]}))
    translator = OpenAITranslator("key", "test-model", client=client)
    out = run(translator.translate(["New Game", "ITEM SHOP"], "en", "ko", "game"))

    assert out == ["새 게임", "아이템 상점"]
    assert completions.kwargs["model"] == "test-model"
    assert json.loads(completions.kwargs["messages"][1]["content"]) == ["New Game", "ITEM SHOP"]
    assert completions.kwargs["response_format"]["type"] == "json_schema"
    assert translator.last_usage == {"input_tokens": 120, "output_tokens": 30}


def test_openai_length_mismatch_is_error():
    client, _ = fake_openai(json.dumps({"translations": ["하나만"]}))
    with pytest.raises(AppError) as exc:
        run(
            OpenAITranslator("key", "m", client=client).translate(["a", "b"], "en", "ko", "general")
        )
    assert exc.value.code == "PROVIDER_UNAVAILABLE"


def test_openai_invalid_json_is_error():
    client, _ = fake_openai("not json")
    with pytest.raises(AppError):
        run(OpenAITranslator("key", "m", client=client).translate(["a"], "en", "ko", "general"))


def test_openai_timeout_becomes_504():
    request = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    client, _ = fake_openai(error=openai.APITimeoutError(request=request))
    with pytest.raises(AppError) as exc:
        run(OpenAITranslator("key", "m", client=client).translate(["a"], "en", "ko", "general"))
    assert (exc.value.status_code, exc.value.code) == (504, "TIMEOUT")


def test_instructions_include_languages_and_mode():
    text = build_instructions("en", "ko", "game")
    assert "English" in text and "Korean" in text and "video game" in text


def test_instructions_auto_source_asks_to_detect():
    text = build_instructions("auto", "ko", "general")
    assert "detect its language" in text and "auto" not in text


# ---------- 벤치마크 스크립트 ----------


def load_benchmark():
    path = Path(__file__).resolve().parent.parent / "scripts" / "translation_benchmark.py"
    spec = importlib.util.spec_from_file_location("translation_benchmark", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_chrf_scores_identical_high_and_unrelated_low():
    bench = load_benchmark()
    assert bench.chrf("아이템 상점", "아이템 상점") == pytest.approx(100.0)
    assert bench.chrf("완전히 다른 말", "아이템 상점") < 10


def test_samples_file_has_enough_sentences():
    path = Path(__file__).resolve().parent / "data" / "translation_samples.json"
    samples = json.loads(path.read_text(encoding="utf-8"))
    assert len(samples) >= 20
    assert {"menu", "dialogue", "proper_noun", "subtitle"} <= {s["category"] for s in samples}
    assert all(s["text"] and s["reference"] for s in samples)
