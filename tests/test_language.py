"""원본 언어 판별과 sourceLanguage=auto (#14, OCR-06)."""

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.language import (
    UNKNOWN,
    detect_language,
    has_accented_latin,
    latin_looks_foreign,
    resolve_kanji,
)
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
            OcrLine(text="เริ่มเกม", confidence=0.9, bbox=(0, 90, 50, 20)),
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
    assert [b["language"] for b in res.json()["blocks"]] == ["en", "ko", "ja", "th"]


def test_screen_auto_translates_only_supported_languages(client, png_bytes):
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
        "はじめる": ("KO:はじめる", "ja"),
        "เริ่มเกม": (None, "th"),  # 지원하지 않는 언어 (DeepL 에 태국어 없음)
    }
    assert client.app.state.translator.calls == [(["Start"], "en"), (["はじめる"], "ja")]


def test_screen_explicit_source_translates_everything(client, png_bytes):
    # 기존 동작: sourceLanguage=en 이면 판별과 상관없이 모두 번역기로 보낸다
    client.post(
        "/api/v1/screen-translations",
        files={"image": ("f.png", png_bytes, "image/png")},
        data={"frameId": "f1", "targetLanguage": "ko"},
    )
    assert client.app.state.translator.calls == [(["Start", "설정", "はじめる", "เริ่มเกม"], "en")]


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
                {"id": "4", "text": "เริ่มเกม"},
            ],
        },
    )
    assert res.status_code == 200
    items = {i["id"]: (i["translatedText"], i["error"]) for i in res.json()["items"]}
    assert items == {
        "1": ("KO:New Game", None),
        "2": (None, None),
        "3": ("KO:新游戏", None),  # 중국어도 번역 (#131)
        "4": (None, "UNSUPPORTED_LANGUAGE"),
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
    assert [b["translatedText"] for b in result["blocks"]] == [
        "KO:Start",
        None,
        "KO:はじめる",
        None,
    ]


@pytest.mark.parametrize(
    ("languages", "known", "expected"),
    [
        (["zh", "ja", "en"], [], ["ja", "ja", "en"]),  # 같은 화면에 가나가 있으면 일본어
        (["zh", "en"], ["ja"], ["ja", "en"]),  # 직전 화면이 일본어였으면 일본어
        (["zh", "en"], ["en", None], ["zh", "en"]),  # 근거가 없으면 그대로
    ],
)
def test_resolve_kanji(languages, known, expected):
    assert resolve_kanji(languages, known) == expected


class KanjiMenuOcr:
    """첫 프레임은 가나가 있고, 다음 프레임은 한자만 있다."""

    name = "kanji"
    ready = True

    def __init__(self) -> None:
        self.frames = [["はじめる", "設定"], ["開始"]]

    def recognize(self, image):
        return [
            OcrLine(text=t, confidence=0.9, bbox=(0, i * 100, 50, 20))
            for i, t in enumerate(self.frames.pop(0))
        ]


def test_screen_auto_translates_kanji_only_text_in_japanese_session(client, png_bytes):
    client.app.state.ocr_engine = KanjiMenuOcr()
    translated = []
    for frame in ("f1", "f2"):
        res = client.post(
            "/api/v1/screen-translations",
            # 두 번째 이미지는 바이트가 달라야 OCR 을 다시 한다
            files={"image": ("f.png", png_bytes + frame.encode(), "image/png")},
            data={
                "frameId": frame,
                "targetLanguage": "ko",
                "sourceLanguage": "auto",
                "sessionId": "s1",
            },
        )
        translated += [(b["translatedText"], b["language"]) for b in res.json()["blocks"]]
    assert translated == [("KO:はじめる", "ja"), ("KO:設定", "ja"), ("KO:開始", "ja")]


def test_screen_accepts_japanese_source(client, png_bytes):
    res = client.post(
        "/api/v1/screen-translations",
        files={"image": ("f.png", png_bytes, "image/png")},
        data={"frameId": "f1", "targetLanguage": "ko", "sourceLanguage": "ja"},
    )
    assert res.status_code == 200
    assert client.app.state.translator.calls[0][1] == "ja"


# --- 영어가 아닌 라틴 문자 화면 (#131) ---


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Café", True),
        ("Größe", True),
        ("Año nuevo", True),
        ("New Game", False),
        ("HP 100/100", False),
        ("はじめる", False),  # 라틴 문자가 아님
    ],
)
def test_has_accented_latin(text, expected):
    assert has_accented_latin(text) is expected


@pytest.mark.parametrize(
    ("texts", "expected"),
    [
        (["Nouvelle partie", "Paramètres", "Créer"], True),
        (["Épée"], True),  # 문장이 하나면 그 하나로 판단
        (["New Game", "Options", "Quit"], False),
        (["Pokémon", "Bag", "Save"], False),  # 영어 화면에 섞인 고유명사 하나
        ([], False),
    ],
)
def test_latin_looks_foreign(texts, expected):
    assert latin_looks_foreign(texts) is expected


def translate_items(client, texts, source="auto"):
    res = client.post(
        "/api/v1/translations",
        json={
            "requestId": "r1",
            "sourceLanguage": source,
            "targetLanguage": "ko",
            "items": [{"id": str(i), "text": t} for i, t in enumerate(texts)],
        },
    )
    assert res.status_code == 200
    return [i["translatedText"] for i in res.json()["items"]]


def test_auto_french_screen_lets_translator_detect(client):
    texts = ["Nouvelle partie", "Paramètres", "Créer"]
    assert translate_items(client, texts) == [f"KO:{t}" for t in texts]
    # 악센트가 없는 "Nouvelle partie" 도 같은 화면이라 함께 판별 모드로 간다
    assert client.app.state.translator.calls == [(texts, "auto")]


def test_auto_english_screen_stays_english(client):
    translate_items(client, ["Pokémon", "Bag", "Gift"])
    assert client.app.state.translator.calls == [(["Pokémon", "Bag", "Gift"], "en")]


def test_auto_mixed_screen_groups_by_language(client):
    translate_items(client, ["Paramètres", "Créer", "新游戏", "설정"])
    calls = {source: texts for texts, source in client.app.state.translator.calls}
    assert calls == {
        "auto": ["Paramètres", "Créer"],
        "zh": ["新游戏"],  # 가나가 없는 화면의 한자는 중국어
    }


def test_explicit_french_source(client):
    translate_items(client, ["Paramètres"], source="fr")
    assert client.app.state.translator.calls == [(["Paramètres"], "fr")]


# --- 번역 언어 일본어 (#137) ---


def test_translate_english_into_japanese(client):
    res = client.post(
        "/api/v1/translations",
        json={
            "requestId": "r1",
            "sourceLanguage": "en",
            "targetLanguage": "ja",
            "items": [{"id": "1", "text": "New Game"}],
        },
    )
    assert res.status_code == 200
    assert res.json()["items"][0]["translatedText"] == "KO:New Game"  # 가짜 번역기 표시
    assert client.app.state.translator.calls == [(["New Game"], "en")]


def test_auto_into_japanese_keeps_japanese_lines(client, png_bytes):
    res = client.post(
        "/api/v1/screen-translations",
        files={"image": ("f.png", png_bytes, "image/png")},
        data={"frameId": "f1", "targetLanguage": "ja", "sourceLanguage": "auto"},
    )
    assert res.status_code == 200
    blocks = {b["text"]: (b["translatedText"], b["error"]) for b in res.json()["blocks"]}
    assert blocks["Start"] == ("KO:Start", None)
    assert blocks["はじめる"] == (None, None)  # 이미 번역 언어 → 원문 유지
    assert blocks["설정"] == (None, "UNSUPPORTED_LANGUAGE")  # OCR 모델이 한글을 못 읽는다


def test_same_source_and_target_is_rejected(client):
    res = client.post(
        "/api/v1/translations",
        json={
            "requestId": "r1",
            "sourceLanguage": "ja",
            "targetLanguage": "ja",
            "items": [{"id": "1", "text": "はじめる"}],
        },
    )
    assert res.status_code == 400
    assert res.json()["error"]["code"] == "UNSUPPORTED_LANGUAGE"
