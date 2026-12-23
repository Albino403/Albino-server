from pydantic import Field

from app.schemas.common import (
    ANGLE_DESCRIPTION,
    POLYGON_DESCRIPTION,
    BBox,
    CamelModel,
    Polygon,
    examples,
)


class OcrBlock(CamelModel):
    id: str
    text: str
    confidence: float
    bbox: BBox
    changed: bool = True
    # 문자 체계로 판별한 원본 언어 (en, ko, ja, zh, ru, ..., 모르면 und) (OCR-06)
    language: str | None = None
    # 기울어진·뒤집힌 글자용 (OCR-08). bbox 는 이 상자를 감싸는 똑바른 사각형
    polygon: Polygon | None = Field(default=None, description=POLYGON_DESCRIPTION)
    angle: float = Field(default=0.0, description=ANGLE_DESCRIPTION)


class OcrTimings(CamelModel):
    decode_ms: int
    ocr_ms: int


class OcrResponse(CamelModel):
    model_config = examples(
        {
            "frameId": "f-001",
            "skipped": False,
            "imageWidth": 1280,
            "imageHeight": 720,
            "blocks": [
                {
                    "id": "b1",
                    "text": "Welcome, adventurer!",
                    "confidence": 0.97,
                    "bbox": {"x": 412, "y": 588, "width": 356, "height": 38},
                    "changed": True,
                    "language": "en",
                    "polygon": [[412, 588], [768, 588], [768, 626], [412, 626]],
                    "angle": 0.0,
                }
            ],
            "timings": {"decodeMs": 8, "ocrMs": 210},
        }
    )

    frame_id: str
    skipped: bool = False
    image_width: int
    image_height: int
    blocks: list[OcrBlock]
    timings: OcrTimings
