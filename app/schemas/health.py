from typing import Literal

from app.schemas.common import CamelModel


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
    status: Literal["ok", "degraded", "down"]
    version: str
    mock_mode: bool
    ocr: OcrStatus
    translator: TranslatorStatus
    # 음성 자막(/audio-stream)은 선택 기능이라 전체 status 에는 넣지 않는다
    stt: SttStatus
