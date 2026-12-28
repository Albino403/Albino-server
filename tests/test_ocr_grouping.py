from app.services.ocr.base import OcrLine
from app.services.ocr.grouping import group_lines


def line(text, x, y, w, h=30, conf=0.9):
    return OcrLine(text=text, confidence=conf, bbox=(x, y, w, h))


def test_merges_adjacent_words_on_same_line():
    out = group_lines([line("adventurer!", 200, 102, 150), line("Welcome,", 80, 100, 110)])
    assert len(out) == 1
    assert out[0].text == "Welcome, adventurer!"
    assert out[0].bbox == (80, 100, 270, 32)


def test_keeps_far_apart_words_separate():
    out = group_lines([line("HP", 10, 10, 40), line("MENU", 900, 10, 80)])
    assert [ln.text for ln in out] == ["HP", "MENU"]


def test_keeps_different_rows_separate_and_sorted():
    out = group_lines([line("second", 100, 200, 100), line("first", 100, 100, 100)])
    assert [ln.text for ln in out] == ["first", "second"]


def test_merged_confidence_is_length_weighted():
    out = group_lines([line("aaaa", 0, 0, 40, conf=1.0), line("b", 45, 0, 10, conf=0.5)])
    assert abs(out[0].confidence - 0.9) < 1e-9


def test_joins_japanese_without_space():
    out = group_lines([line("冒険を", 80, 100, 90), line("始める", 175, 100, 90)])
    assert [ln.text for ln in out] == ["冒険を始める"]


def test_keeps_space_between_japanese_and_latin():
    out = group_lines([line("レベル", 80, 100, 90), line("MAX", 175, 100, 60)])
    assert [ln.text for ln in out] == ["レベル MAX"]
