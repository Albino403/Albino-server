from fastapi import APIRouter

from app.api.deps import CacheDep, MetricsDep, SessionDep, SettingsDep, TranslatorDep
from app.schemas.common import error_responses
from app.schemas.translation import (
    TranslationItemOut,
    TranslationRequest,
    TranslationResponse,
    TranslationTimings,
)
from app.services.language import detect_language
from app.services.session import SessionTerms
from app.services.translation.service import (
    AUTO,
    RetryPolicy,
    translate_auto,
    translate_with_cache,
    validate_languages,
)

router = APIRouter(tags=["translations"])


@router.post(
    "/translations",
    response_model=TranslationResponse,
    responses=error_responses(400, 401, 413, 429, 500, 503, 504),
)
async def translations(
    body: TranslationRequest,
    settings: SettingsDep,
    translator: TranslatorDep,
    cache: CacheDep,
    sessions: SessionDep,
    metrics: MetricsDep,
) -> TranslationResponse:
    validate_languages(settings, body.source_language, body.target_language)
    texts = [item.text for item in body.items]
    policy = RetryPolicy.from_settings(settings)
    memory = SessionTerms(sessions, body.session_id) if body.session_id else None
    glossary = {entry.source: entry.target for entry in body.glossary}
    if body.source_language == AUTO:
        results, translate_ms = await translate_auto(
            translator,
            cache,
            texts,
            [detect_language(t) for t in texts],
            settings.supported_source_languages,
            body.target_language,
            body.mode,
            policy,
            body.context,
            memory,
            glossary,
        )
    else:
        results, translate_ms = await translate_with_cache(
            translator,
            cache,
            texts,
            body.source_language,
            body.target_language,
            body.mode,
            policy,
            body.context,
            memory,
            glossary,
        )
    metrics.observe_translations(results, translate_ms)
    return TranslationResponse(
        request_id=body.request_id,
        provider=translator.provider,
        items=[
            TranslationItemOut(id=item.id, translated_text=r.text, cached=r.cached, error=r.error)
            for item, r in zip(body.items, results, strict=True)
        ],
        timings=TranslationTimings(translate_ms=translate_ms),
    )
