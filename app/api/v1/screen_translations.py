import time
from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile

from app.api.deps import CacheDep, OcrDep, SessionDep, SettingsDep, TranslatorDep
from app.schemas.common import error_responses
from app.schemas.screen_translation import ScreenBlock, ScreenTimings, ScreenTranslationResponse
from app.schemas.translation import TranslationMode
from app.services.frame import recognize_frame
from app.services.translation.service import (
    RetryPolicy,
    translate_with_cache,
    validate_languages,
)

router = APIRouter(tags=["screen-translations"])


@router.post(
    "/screen-translations",
    response_model=ScreenTranslationResponse,
    responses=error_responses(400, 413, 415, 422, 429, 500, 503, 504),
)
async def screen_translations(
    settings: SettingsDep,
    engine: OcrDep,
    translator: TranslatorDep,
    cache: CacheDep,
    sessions: SessionDep,
    image: Annotated[UploadFile, File(description="PNG 또는 JPEG")],
    frame_id: Annotated[str, Form(alias="frameId")],
    target_language: Annotated[str, Form(alias="targetLanguage")],
    session_id: Annotated[str | None, Form(alias="sessionId")] = None,
    source_language: Annotated[str, Form(alias="sourceLanguage")] = "en",
    mode: Annotated[TranslationMode, Form()] = "general",
    min_confidence: Annotated[float | None, Form(alias="minConfidence", ge=0, le=1)] = None,
) -> ScreenTranslationResponse:
    start = time.perf_counter()
    validate_languages(settings, source_language, target_language)

    frame = await recognize_frame(settings, engine, sessions, image, session_id, min_confidence)
    # 같은 프레임(skipped)이어도 직전 문장을 돌려줘 응답 하나로 오버레이를 다시 그릴 수 있게 한다.
    # 번역은 캐시에서 나오므로 외부 호출은 없다.
    blocks = frame.blocks
    results, translate_ms = await translate_with_cache(
        translator,
        cache,
        [b.text for b in blocks],
        source_language,
        target_language,
        mode,
        RetryPolicy.from_settings(settings),
    )

    return ScreenTranslationResponse(
        frame_id=frame_id,
        skipped=frame.skipped,
        image_width=frame.image_width,
        image_height=frame.image_height,
        blocks=[
            ScreenBlock(
                id=b.id,
                text=b.text,
                translated_text=r.text,
                confidence=b.confidence,
                bbox=b.bbox,
                changed=b.changed,
                cached=r.cached,
            )
            for b, r in zip(blocks, results, strict=True)
        ],
        timings=ScreenTimings(
            decode_ms=frame.decode_ms,
            ocr_ms=frame.ocr_ms,
            translate_ms=translate_ms,
            total_ms=int((time.perf_counter() - start) * 1000),
        ),
    )
