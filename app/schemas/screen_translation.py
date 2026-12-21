from app.schemas.common import BBox, CamelModel


class ScreenBlock(CamelModel):
    id: str
    text: str
    translated_text: str | None
    confidence: float
    bbox: BBox
    changed: bool = True
    cached: bool = False
    # 판별한 원본 언어 (OCR-06). sourceLanguage=auto 면 지원 언어가 아닌 문장은 번역하지 않는다
    language: str | None = None


class ScreenTimings(CamelModel):
    decode_ms: int
    ocr_ms: int
    translate_ms: int
    total_ms: int


class ScreenTranslationResponse(CamelModel):
    frame_id: str
    skipped: bool = False
    image_width: int
    image_height: int
    blocks: list[ScreenBlock]
    timings: ScreenTimings
