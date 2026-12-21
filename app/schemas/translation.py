from typing import Literal

from pydantic import Field

from app.schemas.common import CamelModel

TranslationMode = Literal["general", "game", "education"]


class TranslationItemIn(CamelModel):
    id: str
    text: str = Field(max_length=1000)


class GlossaryEntry(CamelModel):
    source: str
    target: str


class TranslationRequest(CamelModel):
    request_id: str
    session_id: str | None = None
    source_language: str
    target_language: str
    mode: TranslationMode = "general"
    items: list[TranslationItemIn] = Field(min_length=1, max_length=50)
    context: list[str] = Field(default_factory=list)
    glossary: list[GlossaryEntry] = Field(default_factory=list)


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
