from app.schemas.common import BBox, CamelModel


class OcrBlock(CamelModel):
    id: str
    text: str
    confidence: float
    bbox: BBox
    changed: bool = True


class OcrTimings(CamelModel):
    decode_ms: int
    ocr_ms: int


class OcrResponse(CamelModel):
    frame_id: str
    skipped: bool = False
    image_width: int
    image_height: int
    blocks: list[OcrBlock]
    timings: OcrTimings
