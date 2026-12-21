import time
from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile
from fastapi.concurrency import run_in_threadpool

from app.api.deps import OcrDep, SettingsDep
from app.core.config import Settings
from app.schemas.common import BBox
from app.schemas.ocr import OcrBlock, OcrResponse, OcrTimings
from app.services.image import read_image
from app.services.ocr import OcrEngine

router = APIRouter(tags=["ocr"])


async def run_ocr(
    settings: Settings,
    engine: OcrEngine,
    image: UploadFile,
    min_confidence: float | None,
) -> tuple[list[OcrBlock], int, int, int, int]:
    """이미지 디코딩 + OCR + 저신뢰 제거. 반환: (blocks, width, height, decodeMs, ocrMs)"""
    decoded, decode_ms = await read_image(image, settings.max_image_bytes)

    start = time.perf_counter()
    lines = await run_in_threadpool(engine.recognize, decoded)
    ocr_ms = int((time.perf_counter() - start) * 1000)

    threshold = settings.ocr_min_confidence if min_confidence is None else min_confidence
    blocks = [
        OcrBlock(
            id=f"b{i}",
            text=line.text,
            confidence=line.confidence,
            bbox=BBox(x=line.bbox[0], y=line.bbox[1], width=line.bbox[2], height=line.bbox[3]),
        )
        for i, line in enumerate((ln for ln in lines if ln.confidence >= threshold), start=1)
    ]
    return blocks, decoded.width, decoded.height, decode_ms, ocr_ms


@router.post("/ocr", response_model=OcrResponse)
async def ocr(
    settings: SettingsDep,
    engine: OcrDep,
    image: Annotated[UploadFile, File(description="PNG 또는 JPEG")],
    frame_id: Annotated[str, Form(alias="frameId")],
    session_id: Annotated[str | None, Form(alias="sessionId")] = None,
    source_language: Annotated[str, Form(alias="sourceLanguage")] = "en",
    min_confidence: Annotated[float | None, Form(alias="minConfidence", ge=0, le=1)] = None,
) -> OcrResponse:
    # TODO(OCR-04, 05): session_id 기준 직전 프레임 해시 비교로 skipped / changed 계산
    blocks, width, height, decode_ms, ocr_ms = await run_ocr(
        settings, engine, image, min_confidence
    )
    return OcrResponse(
        frame_id=frame_id,
        image_width=width,
        image_height=height,
        blocks=blocks,
        timings=OcrTimings(decode_ms=decode_ms, ocr_ms=ocr_ms),
    )
