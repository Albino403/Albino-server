import time
from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile

from app.api.deps import CacheDep, OcrDep, SessionDep, SettingsDep, TranslatorDep
from app.schemas.screen_translation import ScreenBlock, ScreenTimings, ScreenTranslationResponse
from app.schemas.translation import TranslationMode
from app.services.frame import recognize_frame
from app.services.translation.service import translate_with_cache, validate_languages

router = APIRouter(tags=["screen-translations"])


@router.post("/screen-translations", response_model=ScreenTranslationResponse)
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

    # 세션 연동(중복 프레임 생략)은 다음 커밋에서
    frame = await recognize_frame(settings, engine, sessions, image, None, min_confidence)
    blocks = frame.blocks
    results, translate_ms = await translate_with_cache(
        translator, cache, [b.text for b in blocks], source_language, target_language, mode
    )

    return ScreenTranslationResponse(
        frame_id=frame_id,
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
