"""원본 언어 판별 (OCR-06). 외부 라이브러리 없이 문자 체계(스크립트)로 판별한다.

화면 글자는 짧아서(메뉴 한두 단어) 통계 기반 감지기도 자주 틀린다. 그래서 MVP 에서는
"영어인지, 일본어인지, 이미 한국어인지, 그 밖의 문자인지"를 가르는 데 집중한다.
라틴 문자끼리(영어·프랑스어·독일어 등)는 구분하지 않고 "en" 으로 본다.
영어가 아닌 라틴 문자 화면은 latin_looks_foreign 으로 알아보고 번역기가 판별한다 (#131).
TODO(OCR-06): 키릴·아랍 문자 등은 언어별 OCR 모델이 있어야 읽을 수 있다.
"""

import unicodedata
from collections.abc import Iterable

UNKNOWN = "und"  # 판별 불가 (숫자·기호만 등), ISO 639 의 undetermined

# 문자 이름 앞부분 → 언어. 가장 많이 나온 문자 체계로 정한다
_SCRIPTS = {
    "HANGUL": "ko",
    "HIRAGANA": "ja",
    "KATAKANA": "ja",
    "CJK": "zh",
    "CYRILLIC": "ru",
    "LATIN": "en",
    "ARABIC": "ar",
    "THAI": "th",
    "GREEK": "el",
}


def _script(ch: str) -> str | None:
    try:
        name = unicodedata.name(ch)
    except ValueError:
        return None
    for prefix, lang in _SCRIPTS.items():
        if name.startswith(prefix):
            return lang
    return None


def detect_language(text: str) -> str:
    """가장 많이 쓰인 문자 체계의 언어 코드. 일본어는 한자가 섞여도 가나가 있으면 ja,
    문자가 없으면 "und"."""
    counts: dict[str, int] = {}
    for ch in text:
        if ch.isalpha():
            lang = _script(ch)
            if lang:
                counts[lang] = counts.get(lang, 0) + 1
    if not counts:
        return UNKNOWN
    if counts.get("ja"):
        return "ja"
    # 같은 수면 라틴이 아닌 쪽 (예: "Lv.3 전사" 는 한국어 UI 에 영어 약어가 섞인 것)
    return max(counts, key=lambda k: (counts[k], k != "en"))


def is_japanese_char(ch: str) -> bool:
    """가나 또는 한자. 단어 사이를 띄우지 않는 문자를 가릴 때 쓴다."""
    return _script(ch) in ("ja", "zh")


def resolve_kanji(languages: list[str], known: Iterable[str | None] = ()) -> list[str]:
    """한자만 있는 문장("設定", "開始")은 글자만으로 중국어와 구분할 수 없어 zh 로 판별된다.

    같은 화면(또는 known: 직전 화면)에 일본어가 있으면 그 문장도 일본어로 본다.
    """
    if "ja" not in languages and "ja" not in known:
        return languages
    return ["ja" if lang == "zh" else lang for lang in languages]


def has_accented_latin(text: str) -> bool:
    """영어에 없는 악센트 라틴 문자(é, ü, ñ, ß, ø …)가 있는지."""
    return any(ch.isalpha() and not ch.isascii() and _script(ch) == "en" for ch in text)


def latin_looks_foreign(texts: list[str]) -> bool:
    """라틴 문자 문장 묶음(한 화면)이 영어가 아닌 언어로 보이는지 (#131).

    악센트 문자가 있는 문장이 2개 이상(문장이 하나뿐이면 그 하나)이면 그렇다고 본다.
    "Pokémon" 하나가 섞인 영어 화면은 영어로 둔다. 짧은 영어 단어("Gift", "Kind")를
    번역기가 독일어 등으로 잘못 판별하지 않게, 근거가 없으면 영어로 본다.
    """
    marked = sum(has_accented_latin(t) for t in texts)
    return marked > 0 and marked >= min(2, len(texts))
