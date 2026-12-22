from pydantic import Field

from app.schemas.common import ANGLE_DESCRIPTION, POLYGON_DESCRIPTION, BBox, CamelModel, Polygon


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
    # 기울어진·뒤집힌 글자용 (OCR-08). bbox 는 이 상자를 감싸는 똑바른 사각형
    polygon: Polygon | None = Field(default=None, description=POLYGON_DESCRIPTION)
    angle: float = Field(default=0.0, description=ANGLE_DESCRIPTION)
    # 이 문장만 번역에 실패하면 오류 코드 (translatedText 는 null, 앱은 원문 유지) (ERR-03)
    error: str | None = None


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
