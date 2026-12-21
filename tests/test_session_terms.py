"""세션 안 고유명사 번역 일관성 (#13, TRN-07). 실제 API 는 부르지 않는다."""

import asyncio
import json
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.main import create_app
from app.schemas.common import BBox
from app.schemas.ocr import OcrBlock
from app.services.cache import TranslationCache
from app.services.session import MAX_TERMS, SessionStore, SessionTerms
from app.services.translation.base import TranslationOutput
from app.services.translation.deepl_translator import build_context
from app.services.translation.openai_translator import OpenAITranslator
from app.services.translation.service import relevant_terms, translate_with_cache


def run(coro):
    return asyncio.run(coro)


# ---------- 세션 저장소 ----------


def test_first_translation_wins():
    store = SessionStore(600)
    store.add_terms("s", {"Eldoria": "엘도리아"})
    store.add_terms("s", {"Eldoria": "엘도리아 왕국", "Maren": "마렌"})
    assert store.get_terms("s") == {"Eldoria": "엘도리아", "Maren": "마렌"}


def test_terms_survive_frame_update_and_are_capped():
    store = SessionStore(600)
    store.add_terms("s", {f"Name{i}": f"이름{i}" for i in range(MAX_TERMS + 10)})
    block = OcrBlock(id="b1", text="x", confidence=1, bbox=BBox(x=0, y=0, width=1, height=1))
    store.update("s", "hash", 10, 10, [block])
    assert len(store.get_terms("s")) == MAX_TERMS


def test_terms_deleted_with_session():
    store = SessionStore(600)
    store.add_terms("s", {"Eldoria": "엘도리아"})
    store.delete("s")
    assert store.get_terms("s") == {}


def test_relevant_terms():
    terms = {"Eldoria": "엘도리아", "Maren": "마렌"}
    assert relevant_terms(terms, ["Welcome to Eldoria"]) == {"Eldoria": "엘도리아"}


# ---------- 서비스 ----------


class LearningTranslator:
    """처음 보는 고유명사는 '새 번역'으로 알려주고, 받은 terms 는 그대로 지킨다."""

    provider = "learning"
    ready = True

    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def translate(self, texts, source_language, target_language, mode, **kw):
        return (
            await self.translate_learning_terms(texts, source_language, target_language, mode, **kw)
        ).texts

    async def translate_learning_terms(
        self, texts, source_language, target_language, mode, context=None, terms=None, **_
    ):
        self.calls.append({"texts": texts, "terms": terms})
        terms = terms or {}
        name = "엘도리아" if "Eldoria" not in terms else terms["Eldoria"]
        out = [t.replace("Eldoria", name) for t in texts]
        new = {} if "Eldoria" in terms else {"Eldoria": name}
        return TranslationOutput(out, new)


def test_service_learns_and_reuses_terms():
    store, cache, translator = SessionStore(600), TranslationCache(100), LearningTranslator()
    memory = SessionTerms(store, "s")
    run(
        translate_with_cache(
            translator, cache, ["Go to Eldoria"], "en", "ko", "game", memory=memory
        )
    )
    assert store.get_terms("s") == {"Eldoria": "엘도리아"}

    run(
        translate_with_cache(
            translator, cache, ["Eldoria is far"], "en", "ko", "game", memory=memory
        )
    )
    assert translator.calls[1]["terms"] == {"Eldoria": "엘도리아"}


def test_explicit_terms_override_memory():
    store, translator = SessionStore(600), LearningTranslator()
    store.add_terms("s", {"Eldoria": "엘도리아"})
    run(
        translate_with_cache(
            translator,
            TranslationCache(10),
            ["Eldoria"],
            "en",
            "ko",
            "general",
            memory=SessionTerms(store, "s"),
            glossary={"Eldoria": "엘도라"},
        )
    )
    assert translator.calls[0]["terms"] == {"Eldoria": "엘도라"}


def test_without_session_no_learning():
    translator = LearningTranslator()
    run(translate_with_cache(translator, TranslationCache(10), ["Eldoria"], "en", "ko", "general"))
    # memory 가 없으면 학습 메서드 대신 translate 를 쓰고 terms 도 넘기지 않는다
    assert translator.calls == [{"texts": ["Eldoria"], "terms": None}]


# ---------- OpenAI ----------


def fake_openai(content: dict):
    captured = {}

    async def create(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(content)))],
            usage=None,
        )

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    return client, captured


def test_openai_learning_mode_returns_terms():
    client, captured = fake_openai(
        {
            "translations": ["엘도리아로 가라"],
            "terms": [{"source": "Eldoria", "target": "엘도리아"}],
        }
    )
    out = run(
        OpenAITranslator("k", "m", client=client).translate_learning_terms(
            ["Go to Eldoria"], "en", "ko", "game", terms={"Maren": "마렌"}
        )
    )
    assert out == TranslationOutput(["엘도리아로 가라"], {"Eldoria": "엘도리아"})
    assert captured["response_format"]["json_schema"]["name"] == "translations_with_terms"
    assert any("마렌" in m["content"] for m in captured["messages"] if m["role"] == "system")


def test_openai_plain_translate_uses_simple_schema():
    client, captured = fake_openai({"translations": ["안녕"]})
    assert run(
        OpenAITranslator("k", "m", client=client).translate(["Hi"], "en", "ko", "general")
    ) == ["안녕"]
    assert captured["response_format"]["json_schema"]["name"] == "translations"


def test_deepl_context_includes_terms():
    assert build_context("general", None, {"Eldoria": "엘도리아"}) == "Names: Eldoria = 엘도리아"


# ---------- API ----------


def test_translations_with_session_keeps_term_consistent():
    translator = LearningTranslator()
    body = {"requestId": "r", "sessionId": "s1", "sourceLanguage": "en", "targetLanguage": "ko"}
    with TestClient(create_app()) as client:
        client.app.state.translator = translator
        client.post(
            "/api/v1/translations", json={**body, "items": [{"id": "1", "text": "Eldoria"}]}
        )
        client.post(
            "/api/v1/translations",
            json={**body, "items": [{"id": "1", "text": "Eldoria awaits"}]},
        )
        assert client.app.state.session_store.get_terms("s1") == {"Eldoria": "엘도리아"}
    assert translator.calls[1]["terms"] == {"Eldoria": "엘도리아"}
