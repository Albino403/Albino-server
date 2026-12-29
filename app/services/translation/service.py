import asyncio
import hashlib
import json
import logging
import math
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol, TypeVar

from app.core.config import Settings
from app.core.errors import AppError
from app.services.cache import TranslationCache
from app.services.language import latin_looks_foreign
from app.services.translation.base import (
    AUTO,
    TranslationContentError,
    TranslationOutput,
    Translator,
)

T = TypeVar("T")

logger = logging.getLogger("albino.translation")


@dataclass
class TranslatedText:
    text: str | None
    cached: bool
    error: str | None = None


def has_letters(text: str) -> bool:
    """글자(문자 체계 상관없이)가 하나라도 있으면 True. 숫자·기호·공백만이면 False (#118)."""
    return any(ch.isalpha() for ch in text)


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
# 상한까지 이보다 적게 남았으면 부르지 않는다. 이 시간 안에 끝나는 번역 호출은 없고,
# Windows 타이머(약 15ms 단위)가 조금 일찍 깨어나 남는 몇 ms 로 헛호출하지 않게 한다
MIN_CALL_SECONDS = 0.05


@dataclass(frozen=True)
class RetryPolicy:
    timeout_seconds: float = 1.0
    max_retries: int = 1
    base_delay_seconds: float = 0.2
    # 요청 전체 번역 상한 시각 (time.monotonic 기준, #64). None 이면 상한 없음
    deadline: float | None = None

    @classmethod
    def from_settings(cls, settings: Settings) -> "RetryPolicy":
        """요청마다 새로 만든다. 상한은 만든 시점부터 translation_deadline_seconds 뒤."""
        return cls(
            timeout_seconds=settings.translation_timeout_seconds,
            max_retries=settings.translation_max_retries,
            base_delay_seconds=settings.translation_retry_base_seconds,
            deadline=time.monotonic() + settings.translation_deadline_seconds,
        )

    def remaining(self) -> float:
        """상한까지 남은 초 (상한이 없으면 inf)."""
        return math.inf if self.deadline is None else self.deadline - time.monotonic()


async def _with_retry(
    translator: Translator, policy: RetryPolicy, call: Callable[[], Awaitable[T]]
) -> T:
    """제한 시간을 두고 call 을 부르고, 일시 오류면 base, base*2, ... 만큼 쉬고 재시도한다.

    호출마다 제한 시간은 timeout_seconds 와 요청 전체 상한까지 남은 시간 중 짧은 쪽.
    상한 안에 다시 시도할 시간이 없으면 재시도하지 않는다 (#64).
    끝까지 실패하면 마지막 오류(503 PROVIDER_UNAVAILABLE 또는 504 TIMEOUT)를 던진다.
    설정이 안 된 번역기(ready=False)는 재시도하지 않는다.
    """
    if not translator.ready:
        return await call()

    for attempt in range(policy.max_retries + 1):
        remaining = policy.remaining()
        if remaining < MIN_CALL_SECONDS:
            # 나눠 보내기·언어별 번역에서 앞 호출이 상한을 다 쓴 경우
            raise AppError(504, "TIMEOUT", "translation deadline exceeded")
        timeout = min(policy.timeout_seconds, remaining)
        try:
            return await asyncio.wait_for(call(), timeout)
        except TimeoutError:
            error = AppError(504, "TIMEOUT", f"translation took longer than {timeout:.2f}s")
        except AppError as exc:
            # 내용 오류는 같은 묶음을 다시 보내지 않고 나눠 보낸다 (_translate_splitting)
            if exc.status_code not in RETRYABLE_STATUS or isinstance(exc, TranslationContentError):
                raise
            error = exc
        delay = policy.base_delay_seconds * 2**attempt
        # 키 오류처럼 번역기가 스스로 사용 불가로 바뀌었거나, 쉬고 나면 상한이면 더 기다리지 않는다
        if (
            attempt == policy.max_retries
            or not translator.ready
            or policy.remaining() < delay + MIN_CALL_SECONDS
        ):
            raise error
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


def _extra(
    context: list[str] | None,
    terms: dict[str, str] | None,
    glossary: dict[str, str] | None = None,
) -> dict:
    # 있을 때만 넘긴다 (context·terms·glossary 를 모르는 번역기 구현도 그대로 동작)
    extra: dict = {}
    if context:
        extra["context"] = context
    if terms:
        extra["terms"] = terms
    if glossary:
        extra["glossary"] = glossary
    return extra


async def call_translator(
    translator: Translator,
    texts: list[str],
    source: str,
    target: str,
    mode: str,
    policy: RetryPolicy,
    context: list[str] | None = None,
    terms: dict[str, str] | None = None,
    glossary: dict[str, str] | None = None,
) -> list[str]:
    extra = _extra(context, terms, glossary)
    return await _with_retry(
        translator, policy, lambda: translator.translate(texts, source, target, mode, **extra)
    )


async def call_translator_learning(
    translator: Translator,
    texts: list[str],
    source: str,
    target: str,
    mode: str,
    policy: RetryPolicy,
    context: list[str] | None = None,
    terms: dict[str, str] | None = None,
    glossary: dict[str, str] | None = None,
) -> TranslationOutput:
    """고유명사도 알려주는 번역기면 그걸 쓰고, 아니면 번역만 한다 (TRN-07)."""
    learn = getattr(translator, "translate_learning_terms", None)
    if learn is None:
        return TranslationOutput(
            await call_translator(
                translator, texts, source, target, mode, policy, context, terms, glossary
            )
        )
    extra = _extra(context, terms, glossary)
    return await _with_retry(
        translator, policy, lambda: learn(texts, source, target, mode, **extra)
    )


class TermMemory(Protocol):
    """세션 고유명사 기억 (SessionTerms). 테스트에서는 dict 로 흉내 낸다."""

    def get(self) -> dict[str, str]: ...

    def add(self, terms: dict[str, str]) -> None: ...


def relevant_terms(terms: dict[str, str], texts: list[str]) -> dict[str, str]:
    """번역할 문장에 실제로 나오는 용어만 (프롬프트를 짧게)."""
    return {k: v for k, v in terms.items() if any(k in t for t in texts)}


# sourceLanguage 로 "auto" 를 주면 문장마다 언어를 판별한다 (OCR-06)
@dataclass
class _Batch:
    texts: list[str | None]  # None = 이 문장은 번역 실패
    errors: list[str | None]
    new_terms: dict[str, str]


async def _translate_splitting(
    run: Callable[[list[str]], Awaitable[TranslationOutput]], texts: list[str]
) -> _Batch:
    """묶음을 번역하고, 응답 내용 오류면 반으로 나눠 다시 보내 실패한 문장만 골라낸다 (ERR-03).

    공급자 장애(네트워크·시간 초과·5xx)는 나눠도 소용없어 그대로 올려 보낸다 → 요청 전체 503/504.
    나눈 두 쪽은 동시에 보내므로 추가 지연은 대략 log2(문장 수) 번의 왕복이다.
    """
    try:
        out = await run(texts)
        return _Batch(list(out.texts), [None] * len(texts), dict(out.new_terms))
    except TranslationContentError as exc:
        if len(texts) == 1:
            logger.warning("translation failed for 1 text: %s", exc.message)
            return _Batch([None], [exc.code], {})
        logger.warning("translation content error for %d texts, splitting", len(texts))
    mid = len(texts) // 2
    halves = await asyncio.gather(
        _translate_splitting(run, texts[:mid]),
        _translate_splitting(run, texts[mid:]),
        return_exceptions=True,
    )
    for half in halves:
        if isinstance(half, BaseException):
            raise half
    left, right = halves
    return _Batch(
        left.texts + right.texts,
        left.errors + right.errors,
        {**left.new_terms, **right.new_terms},
    )


def glossary_variant(glossary: dict[str, str] | None, text: str) -> str:
    """이 문장에 쓰인 용어집 항목의 지문 (캐시 키용). 쓰인 항목이 없으면 ""."""
    used = relevant_terms(glossary or {}, [text])
    if not used:
        return ""
    raw = json.dumps(sorted(used.items()), ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


def validate_languages(settings: Settings, source: str, target: str) -> None:
    if source != AUTO and source not in settings.supported_source_languages:
        raise AppError(400, "UNSUPPORTED_LANGUAGE", f"unsupported source language: {source}")
    if target not in settings.supported_target_languages:
        raise AppError(400, "UNSUPPORTED_LANGUAGE", f"unsupported target language: {target}")
    if source == target:
        # 같은 언어로 번역할 수 없다 (DeepL 도 거절한다). auto 면 같은 언어 문장은 원문 유지
        raise AppError(400, "UNSUPPORTED_LANGUAGE", f"source and target are both {target}")


async def translate_with_cache(
    translator: Translator,
    cache: TranslationCache,
    texts: list[str],
    source: str,
    target: str,
    mode: str,
    policy: RetryPolicy | None = None,
    context: list[str] | None = None,
    memory: TermMemory | None = None,
    glossary: dict[str, str] | None = None,
    keep_original_on_failure: bool = False,
) -> tuple[list[TranslatedText], int]:
    """캐시에 있는 문장은 재사용하고, 없는 문장만 묶어서 번역기에 보낸다.

    글자 없이 숫자·기호만인 문장은 번역기에 보내지 않고 원문을 그대로 돌려준다 (#118).

    context(직전 문장)는 번역 품질용 참고라 캐시 키에 넣지 않는다. 같은 문장은 문맥이 달라도
    처음 번역한 결과를 재사용한다 (넣으면 대화가 이어질 때마다 캐시가 거의 안 맞는다).

    memory: 세션 고유명사 기억. 있으면 기억한 번역을 지키게 하고 새로 나온 고유명사를 기억한다.
    glossary: 사용자 용어집 (TRN-08). memory 보다 우선한다. 용어집 단어가 들어간 문장은
              용어집 내용별로 따로 캐시한다 (다른 용어집으로 번역한 결과를 재사용하지 않게).

    일부 문장만 실패하면(응답 내용 오류) 그 문장만 text None + error 로 돌려준다 (ERR-03).
    공급자 장애·시간 초과면 AppError(503/504) 를 던진다.
    keep_original_on_failure=True 면 던지지 않고 번역하지 못한 문장만 text None +
    error(PROVIDER_UNAVAILABLE / TIMEOUT). 캐시에 있던 번역은 그대로 돌려준다 (화면 번역, #64).

    반환: (texts 와 같은 순서의 결과, 번역 소요 ms)
    """
    results: list[TranslatedText | None] = [None] * len(texts)
    misses: dict[str, list[int]] = {}

    def key(text: str):
        return cache.key(text, source, target, mode, glossary_variant(glossary, text))

    for i, text in enumerate(texts):
        if not has_letters(text):
            # 게임 수치·기호("34", "£972,336", "1/3")는 번역할 게 없다. 번역기로 보내면 비용만 들고
            # "€486.168" → "486.168 유로" 처럼 표기가 바뀐다 (#118). 원문을 그대로 돌려준다
            results[i] = TranslatedText(text, cached=False)
            continue
        hit = cache.get(key(text))
        if hit is not None:
            results[i] = TranslatedText(hit, cached=True)
        else:
            misses.setdefault(text, []).append(i)

    start = time.perf_counter()
    if misses:
        unique = list(misses)
        known = {**(memory.get() if memory else {}), **(glossary or {})}
        policy = policy or RetryPolicy()
        trimmed = trim_context(context)

        async def run(batch: list[str]) -> TranslationOutput:
            args = (translator, batch, source, target, mode, policy)
            extra = (trimmed, relevant_terms(known, batch), glossary or None)
            if memory is not None:
                return await call_translator_learning(*args, *extra)
            return TranslationOutput(await call_translator(*args, *extra))

        try:
            batch = await _translate_splitting(run, unique)
        except AppError as exc:
            if not keep_original_on_failure or exc.status_code not in RETRYABLE_STATUS:
                raise
            logger.warning(
                "translation failed (%s), keeping %d texts original", exc.code, len(unique)
            )
            batch = _Batch([None] * len(unique), [exc.code] * len(unique), {})
        if memory is not None:
            memory.add(batch.new_terms)
        for text, out, error in zip(unique, batch.texts, batch.errors, strict=True):
            if out is not None:
                cache.set(key(text), out)  # 실패한 문장은 캐시하지 않는다
            for i in misses[text]:
                results[i] = TranslatedText(out, cached=False, error=error)
    translate_ms = int((time.perf_counter() - start) * 1000)

    # 문장 원문은 남기지 않는다 (화면 내용이 로그에 쌓이지 않게). 개수만 기록
    symbol_only = sum(not has_letters(t) for t in texts)
    if texts:
        logger.info(
            "translate: %d texts, %d symbol-only, %d cache hits, %d sent to %s, %dms",
            len(texts),
            symbol_only,
            len(texts) - symbol_only - sum(len(v) for v in misses.values()),
            len(misses),
            translator.provider,
            translate_ms,
        )

    return [r for r in results if r is not None], translate_ms


async def translate_auto(
    translator: Translator,
    cache: TranslationCache,
    texts: list[str],
    languages: list[str],
    supported: tuple[str, ...],
    target: str,
    mode: str,
    policy: RetryPolicy | None = None,
    context: list[str] | None = None,
    memory: TermMemory | None = None,
    glossary: dict[str, str] | None = None,
    keep_original_on_failure: bool = False,
) -> tuple[list[TranslatedText], int]:
    """sourceLanguage=auto: 판별한 언어별로 묶어 번역한다 (OCR-06).

    - 목표 언어와 같은 문장(예: 화면에 이미 있는 한국어)은 번역하지 않는다 → text None (원문 유지)
    - 지원하지 않는 언어·판별 불가는 번역하지 않는다 → text None, error UNSUPPORTED_LANGUAGE
    - 라틴 문자("en")는 영어가 아닌 언어로 보이면(악센트 문자) 원본 언어를 AUTO 로 보내
      번역기가 프랑스어·독일어 등을 판별하게 한다 (#131)
    """
    results = [TranslatedText(None, cached=False) for _ in texts]
    groups: dict[str, list[int]] = {}
    for i, lang in enumerate(languages):
        if lang == target:
            continue
        if lang not in supported:
            results[i] = TranslatedText(None, cached=False, error="UNSUPPORTED_LANGUAGE")
            continue
        groups.setdefault(lang, []).append(i)
    if "en" in groups and latin_looks_foreign([texts[i] for i in groups["en"]]):
        groups[AUTO] = groups.pop("en")

    total_ms = 0
    for lang, idxs in groups.items():
        out, ms = await translate_with_cache(
            translator,
            cache,
            [texts[i] for i in idxs],
            lang,
            target,
            mode,
            policy,
            context,
            memory,
            glossary,
            keep_original_on_failure,
        )
        total_ms += ms
        for i, r in zip(idxs, out, strict=True):
            results[i] = r
    return results, total_ms
