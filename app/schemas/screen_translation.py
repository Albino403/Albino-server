from app.schemas.common import BBox, CamelModel


class ScreenBlock(CamelModel):
    id: str
    text: str
    translated_text: str | None
    confidence: float
    bbox: BBox
    changed: bool = True
    cached: bool = False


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
