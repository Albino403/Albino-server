"""사용자 용어집 (#16, TRN-08). 실제 API 는 부르지 않는다."""

import asyncio
import json
from types import SimpleNamespace

import deepl
import pytest
from fastapi.testclient import TestClient

from app.core.errors import AppError
from app.main import create_app
from app.services.cache import TranslationCache
from app.services.translation import deepl_translator
from app.services.translation.deepl_translator import DeepLTranslator
from app.services.translation.mock import MockTranslator
from app.services.translation.service import glossary_variant, translate_with_cache

GLOSSARY = {"Eldoria": "엘도라", "Potion": "물약"}


def run(coro):
    return asyncio.run(coro)


class GlossaryTranslator:
    """용어집 항목을 그대로 바꿔 끼우는 가짜 번역기. 받은 인자를 기록한다."""

    provider = "fake"
    ready = True

    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def translate(self, texts, source, target, mode, context=None, terms=None, glossary=None):
        self.calls.append({"texts": texts, "terms": terms, "glossary": glossary})
        out = []
        for t in texts:
            for k, v in (terms or {}).items():
                t = t.replace(k, v)
            out.append(t)
        return out


# ---------- 서비스 ----------


def test_relevant_terms_and_full_glossary_are_passed():
    translator = GlossaryTranslator()
    results, _ = run(
        translate_with_cache(
            translator, TranslationCache(10), ["Go to Eldoria"], "en", "ko", "game",
            glossary=GLOSSARY,
        )
    )  # fmt: skip
    assert results[0].text == "Go to 엘도라"
    # 프롬프트용 terms 는 문장에 나온 것만, glossary 는 전체 (DeepL 용어집용)
    assert translator.calls[0]["terms"] == {"Eldoria": "엘도라"}
    assert translator.calls[0]["glossary"] == GLOSSARY


def test_without_glossary_nothing_extra_is_passed():
    translator = GlossaryTranslator()
    run(translate_with_cache(translator, TranslationCache(10), ["Hi"], "en", "ko", "general"))
    assert translator.calls[0] == {"texts": ["Hi"], "terms": None, "glossary": None}


def test_cache_separates_sentences_by_used_glossary_entries():
    translator, cache = GlossaryTranslator(), TranslationCache(10)
    run(translate_with_cache(translator, cache, ["Go to Eldoria"], "en", "ko", "game"))
    out, _ = run(
        translate_with_cache(
            translator, cache, ["Go to Eldoria"], "en", "ko", "game", glossary=GLOSSARY
        )
    )
    # 용어집 없이 번역한 결과를 재사용하면 안 된다
    assert out[0].cached is False
    assert out[0].text == "Go to 엘도라"

    out, _ = run(
        translate_with_cache(
            translator, cache, ["Go to Eldoria"], "en", "ko", "game",
            glossary={"Eldoria": "엘도리아"},
        )
    )  # fmt: skip
    assert out[0].cached is False
    assert out[0].text == "Go to 엘도리아"
    assert len(translator.calls) == 3


def test_sentences_without_glossary_words_share_cache():
    translator, cache = GlossaryTranslator(), TranslationCache(10)
    run(translate_with_cache(translator, cache, ["Start"], "en", "ko", "general"))
    out, _ = run(
        translate_with_cache(translator, cache, ["Start"], "en", "ko", "general", glossary=GLOSSARY)
    )
    assert out[0].cached is True
    assert len(translator.calls) == 1


def test_glossary_variant():
    assert glossary_variant(None, "Eldoria") == ""
    assert glossary_variant(GLOSSARY, "Start") == ""
    a = glossary_variant(GLOSSARY, "Eldoria")
    assert a and a == glossary_variant({"Eldoria": "엘도라", "Sword": "검"}, "Eldoria")
    assert a != glossary_variant({"Eldoria": "엘도리아"}, "Eldoria")


def test_mock_ignores_glossary():
    out = run(MockTranslator().translate(["ITEM SHOP"], "en", "ko", "game", glossary=GLOSSARY))
    assert out == ["아이템 상점"]


# ---------- DeepL ----------


class FakeDeepL:
    def __init__(self, create_error: Exception | None = None) -> None:
        self.create_error = create_error
        self.created: list[tuple] = []
        self.deleted: list[str] = []
        self.glossary = "unset"

    def create_glossary(self, name, source_lang, target_lang, entries):
        if self.create_error:
            raise self.create_error
        self.created.append((name, source_lang, target_lang, dict(entries)))
        return SimpleNamespace(glossary_id=f"g{len(self.created)}")

    def delete_glossary(self, glossary):
        self.deleted.append(glossary)

    def translate_text(self, text, source_lang=None, target_lang=None, context=None, **kw):
        self.glossary = kw.get("glossary")
        return [SimpleNamespace(text=f"KO:{t}", billed_characters=0) for t in text]


def test_deepl_creates_glossary_once_and_reuses_it():
    fake = FakeDeepL()
    t = DeepLTranslator("k", client=fake)
    run(t.translate(["Eldoria"], "en", "ko", "game", glossary=GLOSSARY))
    assert fake.glossary == "g1"
    assert fake.created[0][1:] == ("EN", "KO", GLOSSARY)
    run(t.translate(["Potion"], "en", "ko", "game", glossary=dict(reversed(GLOSSARY.items()))))
    assert fake.glossary == "g1"  # 순서만 다른 같은 용어집
    assert len(fake.created) == 1


def test_deepl_auto_source_skips_glossary():
    # DeepL 용어집은 원본 언어가 있어야 만들 수 있다. 판별 모드면 만들지 않는다 (#131)
    fake = FakeDeepL()
    run(
        DeepLTranslator("k", client=fake).translate(
            ["Eldoria"], "auto", "ko", "game", glossary=GLOSSARY
        )
    )
    assert fake.glossary is None
    assert fake.created == []


def test_deepl_without_glossary_sends_none():
    fake = FakeDeepL()
    run(DeepLTranslator("k", client=fake).translate(["Hi"], "en", "ko", "general"))
    assert fake.glossary is None
    assert fake.created == []


def test_deepl_evicts_old_glossaries(monkeypatch):
    monkeypatch.setattr(deepl_translator, "MAX_GLOSSARIES", 2)
    fake = FakeDeepL()
    t = DeepLTranslator("k", client=fake)
    for i in range(3):
        run(t.translate(["x"], "en", "ko", "general", glossary={f"w{i}": "단어"}))
    assert fake.deleted == ["g1"]


def test_deepl_glossary_failure_falls_back_to_hint():
    fake = FakeDeepL(create_error=deepl.DeepLException("unsupported pair"))
    t = DeepLTranslator("k", client=fake)
    out = run(t.translate(["Eldoria"], "en", "ko", "game", terms=GLOSSARY, glossary=GLOSSARY))
    assert out == ["KO:Eldoria"]
    assert fake.glossary is None
    assert t.ready is True


def test_deepl_glossary_auth_error_disables_translator():
    fake = FakeDeepL(create_error=deepl.AuthorizationException("bad key"))
    t = DeepLTranslator("k", client=fake)
    with pytest.raises(AppError) as exc:
        run(t.translate(["Eldoria"], "en", "ko", "game", glossary=GLOSSARY))
    assert exc.value.status_code == 503
    assert t.ready is False


# ---------- API ----------


def post(client, glossary, text="Drink a Potion"):
    return client.post(
        "/api/v1/translations",
        json={
            "requestId": "r1",
            "sourceLanguage": "en",
            "targetLanguage": "ko",
            "items": [{"id": "b1", "text": text}],
            "glossary": glossary,
        },
    )


def test_translations_endpoint_applies_glossary():
    translator = GlossaryTranslator()
    with TestClient(create_app()) as client:
        client.app.state.translator = translator
        res = post(
            client,
            [
                {"source": " Potion ", "target": "회복약"},
                {"source": "Potion", "target": "물약"},  # 같은 source 는 마지막 것
                {"source": "Eldoria", "target": "엘도라"},
            ],
        )
    assert res.status_code == 200
    assert res.json()["items"][0]["translatedText"] == "Drink a 물약"
    assert translator.calls[0]["glossary"] == {"Potion": "물약", "Eldoria": "엘도라"}


def test_translations_endpoint_auto_mode_applies_glossary():
    translator = GlossaryTranslator()
    with TestClient(create_app()) as client:
        client.app.state.translator = translator
        res = client.post(
            "/api/v1/translations",
            json={
                "requestId": "r1",
                "sourceLanguage": "auto",
                "targetLanguage": "ko",
                "items": [{"id": "b1", "text": "Drink a Potion"}],
                "glossary": [{"source": "Potion", "target": "물약"}],
            },
        )
    assert res.json()["items"][0]["translatedText"] == "Drink a 물약"


@pytest.mark.parametrize(
    ("glossary", "status"),
    [
        ([{"source": "  ", "target": "물약"}], 400),
        ([{"source": "Potion"}], 400),
        ([{"source": "x" * 101, "target": "물약"}], 413),
        ([{"source": f"w{i}", "target": "단어"} for i in range(201)], 413),
    ],
)
def test_invalid_glossary(client, glossary, status):
    res = post(client, glossary)
    assert res.status_code == status
    assert "error" in res.json()


# ---------- 화면 번역 (#104) ----------


def post_screen(client, png_bytes, glossary=None, source="en"):
    data = {"frameId": "f1", "sessionId": "s1", "sourceLanguage": source, "targetLanguage": "ko"}
    if glossary is not None:
        data["glossary"] = glossary if isinstance(glossary, str) else json.dumps(glossary)
    return client.post(
        "/api/v1/screen-translations",
        files={"image": ("f.png", png_bytes, "image/png")},
        data=data,
    )


@pytest.mark.parametrize("source", ["en", "auto"])
def test_screen_translations_applies_glossary(png_bytes, source):
    translator = GlossaryTranslator()
    with TestClient(create_app()) as client:
        client.app.state.translator = translator
        plain = post_screen(client, png_bytes, source=source).json()["blocks"]
        text = plain[0]["text"]
        assert plain[0]["translatedText"] == text
        # 같은 화면이라 OCR 은 건너뛰어도 바뀐 용어집은 적용된다
        res = post_screen(client, png_bytes, [{"source": text, "target": "용어"}], source)
    assert res.status_code == 200
    blocks = res.json()["blocks"]
    assert blocks[0]["translatedText"] == "용어"
    assert blocks[0]["cached"] is False
    assert [b["translatedText"] for b in blocks[1:]] == [b["translatedText"] for b in plain[1:]]


def test_screen_translations_without_glossary_is_unchanged(png_bytes):
    translator = GlossaryTranslator()
    with TestClient(create_app()) as client:
        client.app.state.translator = translator
        assert post_screen(client, png_bytes, []).status_code == 200
    assert translator.calls[0]["glossary"] is None


@pytest.mark.parametrize(
    ("glossary", "status", "code"),
    [
        ("not json", 400, "INVALID_REQUEST"),
        ({"source": "Potion", "target": "물약"}, 400, "INVALID_REQUEST"),
        ([{"source": "  ", "target": "물약"}], 400, "INVALID_REQUEST"),
        ([{"source": "x" * 101, "target": "물약"}], 413, "PAYLOAD_TOO_LARGE"),
        ([{"source": f"w{i}", "target": "단어"} for i in range(201)], 413, "PAYLOAD_TOO_LARGE"),
    ],
)
def test_screen_translations_rejects_invalid_glossary(client, png_bytes, glossary, status, code):
    res = post_screen(client, png_bytes, glossary)
    assert res.status_code == status
    error = res.json()["error"]
    assert error["code"] == code
    assert error["message"].startswith("glossary")
