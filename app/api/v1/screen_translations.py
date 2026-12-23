from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile

from app.api.deps import (
    CacheDep,
    MetricsDep,
    OcrDep,
    SessionDep,
    SettingsDep,
    SubtitleDep,
    TranslatorDep,
)
from app.schemas.common import error_responses
from app.schemas.screen_translation import ScreenTranslationResponse
from app.schemas.translation import TranslationMode
from app.services.image import read_upload
from app.services.screen import ScreenServices, translate_screen
from app.services.translation.service import validate_languages

router = APIRouter(tags=["screen-translations"])


@router.post(
    "/screen-translations",
    response_model=ScreenTranslationResponse,
    responses=error_responses(400, 401, 413, 415, 422, 429, 500, 503, 504),
)
async def screen_translations(
    settings: SettingsDep,
    engine: OcrDep,
    translator: TranslatorDep,
    cache: CacheDep,
    sessions: SessionDep,
    subtitles: SubtitleDep,
    metrics: MetricsDep,
    image: Annotated[UploadFile, File(description="PNG 또는 JPEG")],
    frame_id: Annotated[str, Form(alias="frameId")],
    target_language: Annotated[str, Form(alias="targetLanguage")],
    session_id: Annotated[str | None, Form(alias="sessionId")] = None,
    source_language: Annotated[str, Form(alias="sourceLanguage")] = "en",
    mode: Annotated[TranslationMode, Form()] = "general",
    min_confidence: Annotated[float | None, Form(alias="minConfidence", ge=0, le=1)] = None,
) -> ScreenTranslationResponse:
    validate_languages(settings, source_language, target_language)
    data = await read_upload(image, settings.max_image_bytes)
    svc = ScreenServices(settings, engine, translator, cache, sessions, subtitles, metrics)
    return await translate_screen(
        svc,
        data,
        frame_id,
        session_id,
        source_language,
        target_language,
        mode,
        min_confidence,
    )
