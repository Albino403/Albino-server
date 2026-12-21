import logging

from app.core.config import Settings
from app.services.translation.base import Translator, UnavailableTranslator
from app.services.translation.mock import MockTranslator

__all__ = ["Translator", "create_translator"]

logger = logging.getLogger("albino.translation")


def create_translator(settings: Settings) -> Translator:
    """TRANSLATOR_PROVIDER 로 번역기를 고른다. 키가 없으면 서버는 뜨고 ready=False (503)."""
    provider = settings.translator_provider
    if settings.mock_mode or provider == "mock":
        return MockTranslator()

    if provider == "deepl":
        if not settings.deepl_api_key:
            logger.warning("DEEPL_API_KEY is not set")
            return UnavailableTranslator(provider)
        from app.services.translation.deepl_translator import DeepLTranslator

        return DeepLTranslator(
            settings.deepl_api_key, timeout_s=settings.translation_timeout_seconds
        )

    if provider == "openai":
        if not settings.openai_api_key:
            logger.warning("OPENAI_API_KEY is not set")
            return UnavailableTranslator(provider)
        from app.services.translation.openai_translator import OpenAITranslator

        return OpenAITranslator(
            settings.openai_api_key,
            settings.openai_model,
            timeout_s=settings.translation_timeout_seconds,
        )

    logger.warning("unknown TRANSLATOR_PROVIDER: %s", provider)
    return UnavailableTranslator(provider)
