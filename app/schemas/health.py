from typing import Literal

from app.schemas.common import CamelModel


class OcrStatus(CamelModel):
    ready: bool
    engine: str


class TranslatorStatus(CamelModel):
    ready: bool
    provider: str


class HealthResponse(CamelModel):
    status: Literal["ok", "degraded", "down"]
    version: str
    mock_mode: bool
    ocr: OcrStatus
    translator: TranslatorStatus
