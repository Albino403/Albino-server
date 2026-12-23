from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile

from app.api.deps import MetricsDep, OcrDep, SessionDep, SettingsDep
from app.schemas.common import error_responses
from app.schemas.ocr import OcrResponse, OcrTimings
from app.services.frame import recognize_frame
from app.services.image import read_upload

router = APIRouter(tags=["ocr"])


@router.post(
    "/ocr",
    response_model=OcrResponse,
    responses=error_responses(400, 401, 413, 415, 422, 429, 500, 503, 504),
)
async def ocr(
    settings: SettingsDep,
    engine: OcrDep,
    sessions: SessionDep,
    metrics: MetricsDep,
    image: Annotated[UploadFile, File(description="PNG 또는 JPEG")],
    frame_id: Annotated[str, Form(alias="frameId")],
    session_id: Annotated[str | None, Form(alias="sessionId")] = None,
    source_language: Annotated[str, Form(alias="sourceLanguage")] = "en",
    min_confidence: Annotated[float | None, Form(alias="minConfidence", ge=0, le=1)] = None,
) -> OcrResponse:
    data = await read_upload(image, settings.max_image_bytes)
    frame = await recognize_frame(settings, engine, sessions, data, session_id, min_confidence)
    metrics.observe_frame(frame.skipped, frame.ocr_ms)
    return OcrResponse(
        frame_id=frame_id,
        skipped=frame.skipped,
        image_width=frame.image_width,
        image_height=frame.image_height,
        # 명세: skipped 이면 blocks 는 빈 배열 (OCR-05)
        blocks=[] if frame.skipped else frame.blocks,
        timings=OcrTimings(decode_ms=frame.decode_ms, ocr_ms=frame.ocr_ms),
    )
