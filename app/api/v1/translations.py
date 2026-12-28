from fastapi import APIRouter

from app.api.deps import CacheDep, MetricsDep, SessionDep, SettingsDep, TranslatorDep
from app.schemas.common import error_responses
from app.schemas.translation import (
    TranslationItemOut,
    TranslationRequest,
    TranslationResponse,
    TranslationTimings,
)
from app.services.language import detect_language, resolve_kanji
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
    summary="문장 묶음 번역",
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
    """문장 여러 개를 한 번에 번역한다. 결과 `items` 는 요청과 같은 순서·같은 `id`.

    - `sourceLanguage: auto` 면 문장마다 언어를 판별한다.
      지원 언어가 아니면 `error: UNSUPPORTED_LANGUAGE`, 이미 목표 언어인 문장은 그대로 둔다.
    - `mode`: `general`(기본), `game`(게임 대사·UI), `education`
    - `context`: 바로 앞 문장들 (번역 품질 참고용, 번역하지 않는다). `glossary`: 꼭 지킬 용어
    - 같은 문장은 캐시에서 바로 돌려준다 (`cached: true`).
    - 문장 하나만 실패하면 그 항목만 `translatedText: null`, `error` 에 오류 코드.
      앱은 원문을 그대로 둔다.
    """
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
            resolve_kanji([detect_language(t) for t in texts]),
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
