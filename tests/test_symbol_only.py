"""숫자·기호만 있는 문장은 번역기로 보내지 않는다 (#118). 실제 API 는 부르지 않는다."""

import asyncio
import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import create_app
from app.services.cache import TranslationCache
from app.services.ocr.base import OcrLine
from app.services.translation.service import has_letters, translate_with_cache


class RecordingTranslator:
    provider = "recording"
    ready = True

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    async def translate(self, texts, source_language, target_language, mode, context=None):
        self.calls.append(list(texts))
        return [f"[ko] {t}" for t in texts]


def translate(translator, texts, cache=None):
    cache = cache or TranslationCache(100)
    return asyncio.run(translate_with_cache(translator, cache, texts, "en", "ko", "game"))


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("34", False),
        ("£972,336–", False),
        ("1/3", False),
        ("+++", False),
        ("0%", False),
        ("  ", False),
        ("Gold: 120", True),
        ("Turns: 29", True),
        ("x", True),
        ("체력 100", True),  # 영어가 아닌 글자도 글자다
    ],
)
def test_has_letters(text, expected):
    assert has_letters(text) is expected


def test_symbol_only_texts_are_returned_without_calling_translator():
    translator = RecordingTranslator()
    results, _ = translate(translator, ["Gold: 120", "34", "£972,336–", "Start", "1/3"])

    assert translator.calls == [["Gold: 120", "Start"]]  # 글자가 있는 문장만, 한 번에
    assert [r.text for r in results] == ["[ko] Gold: 120", "34", "£972,336–", "[ko] Start", "1/3"]
    assert [r.error for r in results] == [None] * 5
    assert results[1].cached is False


def test_all_symbol_only_never_calls_translator_or_fills_cache():
    translator = RecordingTranslator()
    cache = TranslationCache(100)
    results, _ = translate(translator, ["34", "0%", "+++"], cache)

    assert translator.calls == []
    assert [r.text for r in results] == ["34", "0%", "+++"]
    assert len(cache) == 0


class NumbersOcr:
    name = "numbers"
    ready = True

    def recognize(self, image: Image.Image) -> list[OcrLine]:
        texts = ["Score: 1189", "34", "€486.168"]
        return [
            OcrLine(text=t, confidence=0.95, bbox=(10, 10 + 40 * i, 200, 30))
            for i, t in enumerate(texts)
        ]


def test_screen_translation_keeps_numbers_as_is():
    buf = io.BytesIO()
    Image.new("RGB", (640, 360), "white").save(buf, format="PNG")
    translator = RecordingTranslator()
    with TestClient(create_app()) as client:
        client.app.state.ocr_engine = NumbersOcr()
        client.app.state.translator = translator
        res = client.post(
            "/api/v1/screen-translations",
            files={"image": ("s.png", buf.getvalue(), "image/png")},
            data={"sourceLanguage": "en", "targetLanguage": "ko", "frameId": "f1"},
        )

    assert res.status_code == 200
    blocks = res.json()["blocks"]
    assert [(b["text"], b["translatedText"]) for b in blocks] == [
        ("Score: 1189", "[ko] Score: 1189"),
        ("34", "34"),
        ("€486.168", "€486.168"),  # "486.168 유로" 처럼 바뀌지 않는다
    ]
    assert translator.calls == [["Score: 1189"]]
