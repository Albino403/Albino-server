from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Albino Server"
    version: str = "0.1.0"
    api_prefix: str = "/api/v1"

    mock_mode: bool = True

    ocr_engine: str = "paddleocr"
    translator_provider: str = "deepl"
    deepl_api_key: str = ""
    openai_api_key: str = ""

    max_image_bytes: int = 5 * 1024 * 1024
    ocr_min_confidence: float = 0.5
    translation_cache_size: int = 5000

    supported_source_languages: tuple[str, ...] = ("en",)
    supported_target_languages: tuple[str, ...] = ("ko",)


@lru_cache
def get_settings() -> Settings:
    return Settings()
