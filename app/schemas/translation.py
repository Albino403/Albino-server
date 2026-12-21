from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from app.schemas.common import CamelModel

TranslationMode = Literal["general", "game", "education"]


class TranslationItemIn(CamelModel):
    id: str
    text: str = Field(max_length=1000)


# 용어집 단어: 앞뒤 공백 제거, 1~100자 (DeepL 용어집도 빈 값·앞뒤 공백을 받지 않는다)
GlossaryText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]


class GlossaryEntry(CamelModel):
    """사용자 용어집 항목 (TRN-08). 원문에 source 가 나오면 반드시 target 으로 번역한다."""

    source: GlossaryText
    target: GlossaryText


class TranslationRequest(CamelModel):
    request_id: str
    session_id: str | None = None
    source_language: str
    target_language: str
    mode: TranslationMode = "general"
    items: list[TranslationItemIn] = Field(min_length=1, max_length=50)
    context: list[str] = Field(default_factory=list)
    # 같은 source 가 여러 번 오면 마지막 항목을 쓴다
    glossary: list[GlossaryEntry] = Field(default_factory=list, max_length=200)


class TranslationItemOut(CamelModel):
    id: str
    translated_text: str | None
    cached: bool = False
    error: str | None = None


class TranslationTimings(CamelModel):
    translate_ms: int


class TranslationResponse(CamelModel):
    request_id: str
    provider: str
    items: list[TranslationItemOut]
    timings: TranslationTimings
