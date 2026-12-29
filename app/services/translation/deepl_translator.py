"""DeepL 번역기. 여러 문장을 한 번의 요청으로 묶어 번역한다 (TRN-01)."""

import asyncio
import hashlib
import json
import logging
from collections import OrderedDict

import deepl
from fastapi.concurrency import run_in_threadpool

from app.core.errors import AppError
from app.services.translation.base import AUTO, TranslationContentError

# 우리 언어 코드 → DeepL 언어 코드
_SOURCE = {"en": "EN", "ja": "JA"}
_TARGET = {"ko": "KO", "ja": "JA"}

# DeepL 은 번역 스타일 옵션이 한국어에 거의 없어, 분야 설명을 context 로 넘긴다 (TRN-06).
# context 는 번역되지 않고 과금되지 않는다.
_MODE_CONTEXT = {
    "general": "",
    "game": "Text from a video game menu, sign, or character dialogue.",
    "education": "Text from educational material.",
}


def build_context(
    mode: str, context: list[str] | None, terms: dict[str, str] | None = None
) -> str | None:
    """mode 설명 + 용어 + 직전 문장. DeepL 은 용어를 강제할 수 없어 참고로만 넣는다."""
    term_line = "Names: " + "; ".join(f"{k} = {v}" for k, v in terms.items()) if terms else ""
    parts = [_MODE_CONTEXT.get(mode, ""), term_line, *(context or [])]
    joined = "\n".join(p for p in parts if p)
    return joined or None


# 재시도해도 낫지 않는 오류 (키 오류, 사용량 초과). 한 번 나면 서버를 다시 켤 때까지 ready=False
_FATAL = (deepl.AuthorizationException, deepl.QuotaExceededException)
# 잘못된 요청·너무 큰 요청. 네트워크·429·5xx 는 여기 들지 않는다
_CONTENT_STATUS = (400, 413)

logger = logging.getLogger("albino.translation")

# 만든 DeepL 용어집을 내용 지문으로 기억해 다시 쓴다. 넘치면 오래된 것부터 지운다
MAX_GLOSSARIES = 20


def glossary_key(source: str, target: str, glossary: dict[str, str]) -> str:
    raw = json.dumps([source, target, sorted(glossary.items())], ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


class DeepLTranslator:
    provider = "deepl"

    def __init__(self, api_key: str, timeout_s: float = 2.0, client: object | None = None) -> None:
        """client 는 테스트에서 가짜를 넣을 때만 쓴다.

        재시도는 service.call_translator 가 맡으므로 SDK 자체 재시도는 끈다 (중복되면 지연이 몇 배).
        """
        self._client = client or deepl.DeepLClient(api_key, timeout_s=timeout_s, max_retries=0)
        self.last_usage: dict[str, int] = {}
        self.broken: str | None = None
        self._glossaries: OrderedDict[str, str] = OrderedDict()  # 지문 → DeepL glossary_id
        self._glossary_lock = asyncio.Lock()

    @property
    def ready(self) -> bool:
        return self.broken is None

    def _fail(self, exc: Exception) -> AppError:
        if isinstance(exc, _FATAL):
            self.broken = type(exc).__name__
            logger.error("deepl disabled: %s", self.broken)
        elif getattr(exc, "http_status_code", None) in _CONTENT_STATUS:
            # 요청 내용 때문에 거절됨 → 문장을 나눠 다시 보내면 나머지는 번역된다 (ERR-03)
            return TranslationContentError(f"deepl: {type(exc).__name__}")
        return AppError(503, "PROVIDER_UNAVAILABLE", f"deepl: {type(exc).__name__}")

    async def check(self) -> None:
        """시작할 때 키·사용량 확인 (번역 비용 없음). 키 오류면 ready=False."""
        try:
            await run_in_threadpool(self._client.get_usage)
        except deepl.DeepLException as exc:
            self._fail(exc)
            logger.warning("deepl check failed: %s", type(exc).__name__)

    async def keep_alive(self) -> None:
        """연결을 살려 두는 가벼운 호출 (#121). 사용량 조회라 글자 수를 쓰지 않는다.

        DeepL 은 25~30초 쉬면 연결을 끊고, 다음 번역은 새 연결을 맺느라 1초 넘게 걸린다.
        실패는 그대로 올려 연결 유지 루프가 로그를 정리하게 한다. 키 오류면 ready=False.
        """
        try:
            await run_in_threadpool(self._client.get_usage)
        except deepl.DeepLException as exc:
            raise self._fail(exc) from exc

    async def translate(
        self,
        texts: list[str],
        source_language: str,
        target_language: str,
        mode: str,
        context: list[str] | None = None,
        terms: dict[str, str] | None = None,
        glossary: dict[str, str] | None = None,
    ) -> list[str]:
        if not texts:
            return []
        if self.broken:
            # 키 오류 등으로 꺼진 상태면 공급자를 다시 부르지 않는다
            raise AppError(503, "PROVIDER_UNAVAILABLE", f"deepl: {self.broken}")
        # AUTO 면 source_lang 을 비워 DeepL 이 판별하게 한다 (#131)
        source = (
            None
            if source_language == AUTO
            else _SOURCE.get(source_language, source_language.upper())
        )
        target = _TARGET.get(target_language, target_language.upper())
        extra = {}
        # DeepL 용어집은 원본 언어가 정해져야 만들 수 있다. 판별 모드면 context 의 용어 힌트로만
        if glossary and source:
            glossary_id = await self._glossary_id(source, target, glossary)
            if glossary_id:
                extra["glossary"] = glossary_id
        try:
            results = await run_in_threadpool(
                self._client.translate_text,
                texts,
                source_lang=source,
                target_lang=target,
                context=build_context(mode, context, terms),
                **extra,
            )
        except deepl.DeepLException as exc:
            raise self._fail(exc) from exc

        if not isinstance(results, list):
            results = [results]
        self.last_usage = {
            "billed_characters": sum(r.billed_characters or 0 for r in results),
        }
        return [r.text for r in results]

    async def _glossary_id(self, source: str, target: str, glossary: dict[str, str]) -> str | None:
        """사용자 용어집을 DeepL 용어집으로 만들어 강제한다 (TRN-08).

        같은 내용이면 다시 만들지 않는다.

        만들기에 실패하면(지원하지 않는 언어 쌍 등) None → context 의 용어 힌트로만 번역한다.
        """
        key = glossary_key(source, target, glossary)
        async with self._glossary_lock:
            if key in self._glossaries:
                self._glossaries.move_to_end(key)
                return self._glossaries[key]
            try:
                info = await run_in_threadpool(
                    self._client.create_glossary,
                    f"albino-{key}",
                    source,
                    # 용어집 언어는 지역 구분 없이 (EN-US → EN)
                    target.split("-")[0],
                    glossary,
                )
            except deepl.DeepLException as exc:
                if isinstance(exc, _FATAL):
                    raise self._fail(exc) from exc
                logger.warning("deepl glossary create failed: %s", type(exc).__name__)
                return None
            self._glossaries[key] = info.glossary_id
            while len(self._glossaries) > MAX_GLOSSARIES:
                _, old = self._glossaries.popitem(last=False)
                try:
                    await run_in_threadpool(self._client.delete_glossary, old)
                except deepl.DeepLException:
                    logger.warning("deepl glossary delete failed")
            return info.glossary_id
