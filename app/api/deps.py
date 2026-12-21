from typing import Annotated

from fastapi import Depends, Request

from app.core.config import Settings, get_settings
from app.services.cache import TranslationCache
from app.services.ocr import OcrEngine
from app.services.translation import Translator


def get_ocr_engine(request: Request) -> OcrEngine:
    return request.app.state.ocr_engine


def get_translator(request: Request) -> Translator:
    return request.app.state.translator


def get_translation_cache(request: Request) -> TranslationCache:
    return request.app.state.translation_cache


SettingsDep = Annotated[Settings, Depends(get_settings)]
OcrDep = Annotated[OcrEngine, Depends(get_ocr_engine)]
TranslatorDep = Annotated[Translator, Depends(get_translator)]
CacheDep = Annotated[TranslationCache, Depends(get_translation_cache)]
