from typing import Literal

from app.schemas.common import CamelModel, examples


class OcrStatus(CamelModel):
    ready: bool
    engine: str


class TranslatorStatus(CamelModel):
    ready: bool
    provider: str


class SttStatus(CamelModel):
    ready: bool
    engine: str


class HealthResponse(CamelModel):
    model_config = examples(
        {
            "status": "ok",
            "version": "0.1.0",
            "mockMode": False,
            "ocr": {"ready": True, "engine": "paddleocr"},
            "translator": {"ready": True, "provider": "deepl"},
            "stt": {"ready": False, "engine": "disabled"},
        }
    )

    status: Literal["ok", "degraded", "down"]
    version: str
    mock_mode: bool
    ocr: OcrStatus
    translator: TranslatorStatus
    # 음성 자막(/audio-stream)은 선택 기능이라 전체 status 에는 넣지 않는다
    stt: SttStatus
