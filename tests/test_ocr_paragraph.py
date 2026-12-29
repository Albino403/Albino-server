"""두 줄로 나뉜 한 문장 합치기 (#119)."""

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import create_app
from app.services.ocr.base import OcrLine
from app.services.ocr.paragraph import merge_continued_lines

API = "/api/v1"


def line(text, x, y, w, h=40, conf=0.9, angle=0.0):
    return OcrLine(text=text, confidence=conf, bbox=(x, y, w, h), angle=angle)


def texts(lines):
    return [ln.text for ln in merge_continued_lines(lines)]


# ---------- 합치는 경우 (#119 리허설에서 줄마다 따로 번역된 예) ----------


def test_merges_centered_two_line_subtitle():
    out = merge_continued_lines(
        [
            line("I've been searching for him", 700, 900, 520),
            line("for a very long time.", 760, 948, 400),
        ]
    )
    assert [ln.text for ln in out] == ["I've been searching for him for a very long time."]
    # 두 줄을 감싸는 상자 (앱이 그 안에서 줄바꿈해 그린다)
    assert out[0].bbox == (700, 900, 520, 88)


def test_merges_left_aligned_dialog_continuation():
    assert texts(
        [
            line("Welcome to the race! Collect gifts", 300, 800, 640),
            line("to get items and stay on the track.", 300, 846, 650),
        ]
    ) == ["Welcome to the race! Collect gifts to get items and stay on the track."]


def test_merges_when_upper_line_ends_with_comma():
    assert texts(
        [line("Listen,", 300, 800, 120), line("Captain Reyes is gone.", 300, 846, 400)]
    ) == ["Listen, Captain Reyes is gone."]


def test_merges_three_lines():
    assert texts(
        [
            line("We have to shut it down", 600, 800, 450),
            line("before it reaches the city", 590, 846, 470),
            line("or everyone dies.", 650, 892, 330),
        ]
    ) == ["We have to shut it down before it reaches the city or everyone dies."]


def test_skips_leading_quote_or_dash_when_checking_lowercase():
    assert texts([line("He said", 300, 800, 150), line('"run while you can."', 300, 846, 380)]) == [
        'He said "run while you can."'
    ]


def test_merged_confidence_is_length_weighted():
    out = merge_continued_lines(
        [line("aaaa", 300, 800, 80, conf=1.0), line("b", 300, 846, 20, conf=0.5)]
    )
    assert abs(out[0].confidence - 0.9) < 1e-9


# ---------- 합치지 않는 경우 ----------


def test_keeps_menu_items_separate():
    menu = [line(t, 800, 400 + i * 50, 200) for i, t in enumerate(["New Game", "Continue", "Quit"])]
    assert texts(menu) == ["New Game", "Continue", "Quit"]


def test_keeps_two_finished_sentences_separate():
    assert texts(
        [
            line("The bridge collapsed last night.", 300, 800, 560),
            line("We need to find another way across.", 300, 846, 620),
        ]
    ) == ["The bridge collapsed last night.", "We need to find another way across."]


def test_keeps_far_apart_lines_separate():
    # 간격이 글자 높이(40)의 0.8배(32)보다 넓다
    assert texts([line("first part", 300, 800, 200), line("second part", 300, 880, 200)]) == [
        "first part",
        "second part",
    ]


def test_keeps_different_sizes_separate():
    # 제목(60px) 아래 본문(30px)
    assert texts(
        [line("Chapter one", 300, 700, 300, h=60), line("in the beginning", 300, 765, 300, h=30)]
    ) == [
        "Chapter one",
        "in the beginning",
    ]


def test_keeps_unaligned_lines_separate():
    # 왼쪽 끝도 가운데도 맞지 않는 다른 칸의 글
    assert texts([line("Gold: 1568", 100, 800, 200), line("per turn", 900, 846, 160)]) == [
        "Gold: 1568",
        "per turn",
    ]


def test_keeps_tilted_lines_separate():
    assert texts(
        [line("rotated sign", 300, 800, 200, angle=30), line("and more", 300, 846, 200, angle=30)]
    ) == ["rotated sign", "and more"]


def test_keeps_numbers_below_label_separate():
    assert texts([line("Waiting:", 300, 800, 150), line("1,929 passengers", 300, 846, 300)]) == [
        "Waiting:",
        "1,929 passengers",
    ]


def test_keeps_value_line_and_lowercase_fragment_separate():
    # 실제 스크린샷(OpenTTD)에서 숫자로 끝나는 값 아래 잘못 읽은 조각이 붙던 경우
    assert texts([line("Transfer:£17,430", 300, 800, 300), line("ncon1%", 310, 846, 120)]) == [
        "Transfer:£17,430",
        "ncon1%",
    ]


def test_keeps_sentence_end_and_lowercase_line_separate():
    assert texts([line("Game over.", 300, 800, 200), line("press any key", 300, 846, 260)]) == [
        "Game over.",
        "press any key",
    ]


def test_result_is_sorted_top_to_bottom():
    out = texts(
        [
            line("for a very long time.", 760, 948, 400),
            line("MENU", 10, 10, 100),
            line("I've been searching for him", 700, 900, 520),
        ]
    )
    assert out == ["MENU", "I've been searching for him for a very long time."]


# ---------- API (frame.py 연결) ----------


class SubtitleOcr:
    name = "subtitle"
    ready = True

    def recognize(self, image):
        return [
            line("I've been searching for him", 380, 500, 520),
            line("for a very long time.", 440, 548, 400),
            line("low confidence", 380, 596, 300, conf=0.1),
        ]


def post_ocr(client, png: bytes) -> list[str]:
    res = client.post(
        f"{API}/ocr", files={"image": ("f.png", png, "image/png")}, data={"frameId": "f1"}
    )
    assert res.status_code == 200
    return [b["text"] for b in res.json()["blocks"]]


@pytest.fixture
def merge_client(monkeypatch, request):
    monkeypatch.setenv("OCR_MERGE_LINES", request.param)
    get_settings.cache_clear()
    with TestClient(create_app()) as c:
        c.app.state.ocr_engine = SubtitleOcr()
        yield c
    get_settings.cache_clear()


@pytest.mark.parametrize("merge_client", ["true"], indirect=True)
def test_api_returns_merged_block(merge_client, png_bytes):
    # 저신뢰 줄은 합치기 전에 빠진다
    assert post_ocr(merge_client, png_bytes) == [
        "I've been searching for him for a very long time."
    ]


@pytest.mark.parametrize("merge_client", ["false"], indirect=True)
def test_api_keeps_lines_when_disabled(merge_client, png_bytes):
    assert post_ocr(merge_client, png_bytes) == [
        "I've been searching for him",
        "for a very long time.",
    ]


def test_mock_ocr_output_unchanged(client, png_bytes):
    # mock 응답은 앱 팀과의 계약이다
    res = client.post(
        f"{API}/ocr", files={"image": ("f.png", png_bytes, "image/png")}, data={"frameId": "f1"}
    )
    assert [b["text"] for b in res.json()["blocks"]] == ["Welcome, adventurer!"]


# ---------- 일본어 ----------


@pytest.mark.parametrize(
    ("upper", "lower"),
    [
        ("昨日の夜、森の中で", "不思議な光を見た"),  # 조사로 끝남
        ("ねえ、", "聞いてる？"),  # 쉼표로 끝남
        ("この先には危険な魔物", "がたくさんいるぞ。"),  # 아랫줄이 문장 부호로 끝남
    ],
)
def test_merges_japanese_sentence_without_space(upper, lower):
    assert texts([line(upper, 300, 800, 400), line(lower, 300, 846, 400)]) == [upper + lower]


@pytest.mark.parametrize(
    ("upper", "lower"),
    [
        ("はじめる", "つづける"),
        ("もちもの", "そうび"),  # 조사와 같은 글자로 끝나는 짧은 메뉴
        ("設定", "開始"),
        ("コントローラーの振動", "画面の明るさ"),
        ("準備はできたか？", "では出発しよう。"),
        ("새로운 게임을 시작", "はじめる。"),
    ],
)
def test_keeps_separate_japanese_lines(upper, lower):
    assert texts([line(upper, 300, 800, 400), line(lower, 300, 846, 400)]) == [upper, lower]


def test_merges_when_long_line_box_is_slightly_tilted():
    # 실제 OCR 결과: 아랫줄이 0.9도 기운 것으로 나와 상자가 1.4배 높다
    upper = line("昨日の夜、森の中で", 294, 876, 351, h=46)
    lower = line("不思議な光を見たのじゃ。", 288, 915, 453, h=66, angle=0.9)
    assert texts([upper, lower]) == ["昨日の夜、森の中で不思議な光を見たのじゃ。"]


def test_keeps_larger_text_separate_even_if_tilted():
    upper = line("昨日の夜、森の中で", 294, 876, 351, h=46)
    lower = line("不思議な光を見たのじゃ。", 288, 915, 453, h=76, angle=0.9)
    assert len(texts([upper, lower])) == 2
