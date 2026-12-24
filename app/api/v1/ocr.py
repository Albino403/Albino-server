from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile

from app.api.deps import MetricsDep, OcrDep, OcrGateDep, SessionDep, SettingsDep
from app.schemas.common import error_responses
from app.schemas.ocr import OcrResponse, OcrTimings
from app.services.frame import recognize_frame
from app.services.image import read_upload

router = APIRouter(tags=["ocr"])


@router.post(
    "/ocr",
    summary="화면 캡처에서 글자와 위치 인식",
    response_model=OcrResponse,
    responses=error_responses(400, 401, 413, 415, 422, 429, 500, 503, 504),
)
async def ocr(
    settings: SettingsDep,
    engine: OcrDep,
    gate: OcrGateDep,
    sessions: SessionDep,
    metrics: MetricsDep,
    image: Annotated[UploadFile, File(description="PNG 또는 JPEG")],
    frame_id: Annotated[str, Form(alias="frameId")],
    session_id: Annotated[str | None, Form(alias="sessionId")] = None,
    source_language: Annotated[str, Form(alias="sourceLanguage")] = "en",
    min_confidence: Annotated[float | None, Form(alias="minConfidence", ge=0, le=1)] = None,
) -> OcrResponse:
    """캡처 이미지(PNG·JPEG)에서 글자 줄과 위치(bbox)를 찾는다. 번역은 하지 않는다.

    - bbox 는 **보낸 이미지 기준 픽셀, 원점 왼쪽 위**. 서버가 줄여서 인식해도 원래 크기로 되돌린다.
    - `sessionId` 를 보내면 직전 프레임과 같은 이미지일 때
      `skipped: true`, `blocks: []` 로 OCR 을 생략한다.
    - 글자 줄마다 `changed` 는 직전 프레임에 없던 문장이면 true.
    - `minConfidence` 보다 확신도가 낮은 줄은 뺀다 (안 보내면 서버 기본값 0.5).
    - 이미지는 메모리에서만 처리하고 저장하지 않는다.
    """
    data = await read_upload(image, settings.max_image_bytes)
    frame = await recognize_frame(
        settings, engine, sessions, data, session_id, min_confidence, gate
    )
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
