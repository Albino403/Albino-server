"""원본 언어 판별 (OCR-06). 외부 라이브러리 없이 문자 체계(스크립트)로 판별한다.

화면 글자는 짧아서(메뉴 한두 단어) 통계 기반 감지기도 자주 틀린다. 그래서 MVP 에서는
"영어인지, 이미 한국어인지, 그 밖의 문자인지"를 가르는 데 집중한다.
라틴 문자끼리(영어·프랑스어·독일어 등)는 구분하지 않고 "en" 으로 본다.
TODO(OCR-06): 지원 언어를 늘리면 라틴 계열 구분(사전·통계 감지기)과 언어별 OCR 모델 선택을 붙인다.
"""

import unicodedata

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
