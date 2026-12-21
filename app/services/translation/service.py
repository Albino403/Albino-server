import asyncio
import logging
import time
from dataclasses import dataclass

from app.core.config import Settings
from app.core.errors import AppError
from app.services.cache import TranslationCache
from app.services.translation.base import Translator

logger = logging.getLogger("albino.translation")


@dataclass
class TranslatedText:
    text: str | None
    cached: bool
    error: str | None = None


# 번역기에 넘기는 문맥(TRN-04) 상한. 길면 지연·비용만 늘어서 최근 것만 쓴다
MAX_CONTEXT_LINES = 5
MAX_CONTEXT_CHARS = 1000


def trim_context(context: list[str] | None) -> list[str]:
    """빈 줄을 빼고 최근 MAX_CONTEXT_LINES 줄, 합쳐서 MAX_CONTEXT_CHARS 자까지 (뒤쪽 우선)."""
    lines = [c.strip() for c in context or [] if c and c.strip()][-MAX_CONTEXT_LINES:]
    kept: list[str] = []
    total = 0
    for line in reversed(lines):
        if total + len(line) > MAX_CONTEXT_CHARS:
            break
        kept.append(line)
        total += len(line)
    return list(reversed(kept))


# 잠깐 기다리면 나을 수 있는 오류만 재시도한다 (공급자 일시 장애, 시간 초과)
RETRYABLE_STATUS = {503, 504}


@dataclass(frozen=True)
class RetryPolicy:
    timeout_seconds: float = 2.0
    max_retries: int = 2
    base_delay_seconds: float = 0.2

    @classmethod
    def from_settings(cls, settings: Settings) -> "RetryPolicy":
        return cls(
            timeout_seconds=settings.translation_timeout_seconds,
            max_retries=settings.translation_max_retries,
            base_delay_seconds=settings.translation_retry_base_seconds,
        )


async def call_translator(
    translator: Translator,
    texts: list[str],
    source: str,
    target: str,
    mode: str,
    policy: RetryPolicy,
    context: list[str] | None = None,
) -> list[str]:
    """제한 시간을 두고 번역기를 부르고, 일시 오류면 base, base*2, ... 만큼 쉬고 재시도한다.

    끝까지 실패하면 마지막 오류(503 PROVIDER_UNAVAILABLE 또는 504 TIMEOUT)를 던진다.
    설정이 안 된 번역기(ready=False)는 재시도하지 않는다.
    """
    # 문맥이 있을 때만 넘긴다 (context 를 모르는 번역기 구현도 그대로 동작)
    extra = {"context": context} if context else {}
    if not translator.ready:
        return await translator.translate(texts, source, target, mode, **extra)

    for attempt in range(policy.max_retries + 1):
        try:
            return await asyncio.wait_for(
                translator.translate(texts, source, target, mode, **extra),
                policy.timeout_seconds,
            )
        except TimeoutError:
            error = AppError(
                504, "TIMEOUT", f"translation took longer than {policy.timeout_seconds}s"
            )
        except AppError as exc:
            if exc.status_code not in RETRYABLE_STATUS:
                raise
            error = exc
        # 키 오류처럼 번역기가 스스로 사용 불가로 바뀌었으면 더 기다리지 않는다
        if attempt == policy.max_retries or not translator.ready:
            raise error
        delay = policy.base_delay_seconds * 2**attempt
        logger.warning(
            "translator %s failed (%s), retry %d/%d in %.1fs",
            translator.provider,
            error.code,
            attempt + 1,
            policy.max_retries,
            delay,
        )
        await asyncio.sleep(delay)
    raise AssertionError("unreachable")


def validate_languages(settings: Settings, source: str, target: str) -> None:
    if source not in settings.supported_source_languages:
        raise AppError(400, "UNSUPPORTED_LANGUAGE", f"unsupported source language: {source}")
    if target not in settings.supported_target_languages:
        raise AppError(400, "UNSUPPORTED_LANGUAGE", f"unsupported target language: {target}")


async def translate_with_cache(
    translator: Translator,
    cache: TranslationCache,
    texts: list[str],
    source: str,
    target: str,
    mode: str,
    policy: RetryPolicy | None = None,
    context: list[str] | None = None,
) -> tuple[list[TranslatedText], int]:
    """캐시에 있는 문장은 재사용하고, 없는 문장만 묶어서 번역기에 보낸다.

    context(직전 문장)는 번역 품질용 참고라 캐시 키에 넣지 않는다. 같은 문장은 문맥이 달라도
    처음 번역한 결과를 재사용한다 (넣으면 대화가 이어질 때마다 캐시가 거의 안 맞는다).

    반환: (texts 와 같은 순서의 결과, 번역 소요 ms)
    """
    results: list[TranslatedText | None] = [None] * len(texts)
    misses: dict[str, list[int]] = {}

    for i, text in enumerate(texts):
        hit = cache.get(cache.key(text, source, target, mode))
        if hit is not None:
            results[i] = TranslatedText(hit, cached=True)
        else:
            misses.setdefault(text, []).append(i)

    start = time.perf_counter()
    if misses:
        unique = list(misses)
        translated = await call_translator(
            translator,
            unique,
            source,
            target,
            mode,
            policy or RetryPolicy(),
            trim_context(context),
        )
        for text, out in zip(unique, translated, strict=True):
            cache.set(cache.key(text, source, target, mode), out)
            for i in misses[text]:
                results[i] = TranslatedText(out, cached=False)
    translate_ms = int((time.perf_counter() - start) * 1000)

    # 문장 원문은 남기지 않는다 (화면 내용이 로그에 쌓이지 않게). 개수만 기록
    if texts:
        logger.info(
            "translate: %d texts, %d cache hits, %d sent to %s, %dms",
            len(texts),
            len(texts) - sum(len(v) for v in misses.values()),
            len(misses),
            translator.provider,
            translate_ms,
        )

    return [r for r in results if r is not None], translate_ms
