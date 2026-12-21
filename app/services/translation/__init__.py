from app.core.config import Settings
from app.services.translation.base import Translator, UnavailableTranslator
from app.services.translation.mock import MockTranslator

__all__ = ["Translator", "create_translator"]


def create_translator(settings: Settings) -> Translator:
    if settings.mock_mode:
        return MockTranslator()
    # TODO(번역 PoC): settings.translator_provider 에 따라 DeepL / OpenAI 번역기 반환
    return UnavailableTranslator(settings.translator_provider)
