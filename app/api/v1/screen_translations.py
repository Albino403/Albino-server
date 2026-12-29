from typing import Annotated

from fastapi import APIRouter, File, Form, UploadFile

from app.api.deps import (
    CacheDep,
    KoreanOcrDep,
    MetricsDep,
    OcrDep,
    OcrGateDep,
    SessionDep,
    SettingsDep,
    SubtitleDep,
    TranslatorDep,
)
from app.schemas.common import error_responses
from app.schemas.screen_translation import ScreenTranslationResponse
from app.schemas.translation import TranslationMode, parse_glossary
from app.services.image import read_upload
from app.services.screen import ScreenServices, translate_screen
from app.services.translation.service import validate_languages

router = APIRouter(tags=["screen-translations"])


@router.post(
    "/screen-translations",
    summary="화면 번역 (OCR + 번역 한 번에)",
    response_model=ScreenTranslationResponse,
    responses=error_responses(400, 401, 413, 415, 422, 429, 500, 503, 504),
)
async def screen_translations(
    settings: SettingsDep,
    engine: OcrDep,
    korean_engine: KoreanOcrDep,
    gate: OcrGateDep,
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
    glossary: Annotated[
        str | None,
        Form(
            description="꼭 지킬 용어 JSON 문자열, 최대 200개: "
            '`[{"source": "Captain", "target": "대장"}]` (TRN-08)'
        ),
    ] = None,
) -> ScreenTranslationResponse:
    """캡처 이미지에서 글자를 인식하고 바로 번역해, 원래 위치(bbox)와 함께 돌려준다.

    앱의 기본 흐름이다.

    - bbox 는 **보낸 이미지 기준 픽셀, 원점 왼쪽 위**.
      앱은 이 위치에 `translatedText` 를 덮어 그린다.
    - `sessionId` 를 보내면 같은 화면은 `skipped: true` 로 건너뛰고,
      줄마다 `changed` 로 새 문장을 알려 준다.
    - 문장 하나만 번역에 실패하면 그 줄만 `translatedText: null`, `error` 에 코드 (앱은 원문 유지).
    - `glossary` 는 `/translations` 의 용어집과 같은 형식을 JSON 문자열로 보낸다.
      source 는 대소문자를 구분한다.
    - 계속 보내는 실시간 번역은 WebSocket `/api/v1/stream` 을 쓴다 (맨 위 설명 참고).
    - 이미지는 메모리에서만 처리하고 저장하지 않는다.
    """
    validate_languages(settings, source_language, target_language)
    terms = parse_glossary(glossary)
    data = await read_upload(image, settings.max_image_bytes)
    svc = ScreenServices(
        settings,
        engine,
        translator,
        cache,
        sessions,
        subtitles,
        metrics,
        ocr_gate=gate,
        korean_engine=korean_engine,
    )
    return await translate_screen(
        svc,
        data,
        frame_id,
        session_id,
        source_language,
        target_language,
        mode,
        min_confidence,
        terms,
    )
