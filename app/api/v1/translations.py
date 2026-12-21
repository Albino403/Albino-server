from fastapi import APIRouter

from app.api.deps import CacheDep, SessionDep, SettingsDep, TranslatorDep
from app.schemas.common import error_responses
from app.schemas.translation import (
    TranslationItemOut,
    TranslationRequest,
    TranslationResponse,
    TranslationTimings,
)
from app.services.session import SessionTerms
from app.services.translation.service import (
    RetryPolicy,
    translate_with_cache,
    validate_languages,
)

router = APIRouter(tags=["translations"])


@router.post(
    "/translations",
    response_model=TranslationResponse,
    responses=error_responses(400, 413, 429, 500, 503, 504),
)
async def translations(
    body: TranslationRequest,
    settings: SettingsDep,
    translator: TranslatorDep,
    cache: CacheDep,
    sessions: SessionDep,
) -> TranslationResponse:
    validate_languages(settings, body.source_language, body.target_language)
    results, translate_ms = await translate_with_cache(
        translator,
        cache,
        [item.text for item in body.items],
        body.source_language,
        body.target_language,
        body.mode,
        RetryPolicy.from_settings(settings),
        body.context,
        SessionTerms(sessions, body.session_id) if body.session_id else None,
    )
    return TranslationResponse(
        request_id=body.request_id,
        provider=translator.provider,
        items=[
            TranslationItemOut(id=item.id, translated_text=r.text, cached=r.cached, error=r.error)
            for item, r in zip(body.items, results, strict=True)
        ],
        timings=TranslationTimings(translate_ms=translate_ms),
    )
