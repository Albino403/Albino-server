from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Albino Server"
    version: str = "0.1.0"
    api_prefix: str = "/api/v1"

    mock_mode: bool = True

    # mock | paddleocr
    ocr_engine: str = "paddleocr"
    ocr_det_model: str = "PP-OCRv6_small_det"
    ocr_rec_model: str = "PP-OCRv6_small_rec"
    # 0 이면 원본 크기로 인식, 그 외에는 긴 변을 이 값으로 축소해서 인식
    ocr_max_side: int = 0
    # mock | deepl | openai
    translator_provider: str = "mock"
    deepl_api_key: str = ""
    openai_api_key: str = ""
    # OpenAI 번역 모델 (지연·비용 때문에 경량 모델 권장)
    openai_model: str = "gpt-5.4-mini"

    max_image_bytes: int = 5 * 1024 * 1024
    ocr_min_confidence: float = 0.5
    translation_cache_size: int = 5000

    supported_source_languages: tuple[str, ...] = ("en",)
    supported_target_languages: tuple[str, ...] = ("ko",)


@lru_cache
def get_settings() -> Settings:
    return Settings()
