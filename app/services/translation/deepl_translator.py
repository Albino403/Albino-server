"""DeepL 번역기. 여러 문장을 한 번의 요청으로 묶어 번역한다 (TRN-01)."""

import logging

import deepl
from fastapi.concurrency import run_in_threadpool

from app.core.errors import AppError

# 우리 언어 코드 → DeepL 언어 코드
_SOURCE = {"en": "EN"}
_TARGET = {"ko": "KO"}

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

logger = logging.getLogger("albino.translation")


class DeepLTranslator:
    provider = "deepl"

    def __init__(self, api_key: str, timeout_s: float = 2.0, client: object | None = None) -> None:
        """client 는 테스트에서 가짜를 넣을 때만 쓴다.

        재시도는 service.call_translator 가 맡으므로 SDK 자체 재시도는 끈다 (중복되면 지연이 몇 배).
        """
        self._client = client or deepl.DeepLClient(api_key, timeout_s=timeout_s, max_retries=0)
        self.last_usage: dict[str, int] = {}
        self.broken: str | None = None

    @property
    def ready(self) -> bool:
        return self.broken is None

    def _fail(self, exc: Exception) -> AppError:
        if isinstance(exc, _FATAL):
            self.broken = type(exc).__name__
            logger.error("deepl disabled: %s", self.broken)
        return AppError(503, "PROVIDER_UNAVAILABLE", f"deepl: {type(exc).__name__}")

    async def check(self) -> None:
        """시작할 때 키·사용량 확인 (번역 비용 없음). 키 오류면 ready=False."""
        try:
            await run_in_threadpool(self._client.get_usage)
        except deepl.DeepLException as exc:
            self._fail(exc)
            logger.warning("deepl check failed: %s", type(exc).__name__)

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
        try:
            results = await run_in_threadpool(
                self._client.translate_text,
                texts,
                source_lang=_SOURCE.get(source_language, source_language.upper()),
                target_lang=_TARGET.get(target_language, target_language.upper()),
                context=build_context(mode, context, terms),
            )
        except deepl.DeepLException as exc:
            raise self._fail(exc) from exc

        if not isinstance(results, list):
            results = [results]
        self.last_usage = {
            "billed_characters": sum(r.billed_characters or 0 for r in results),
        }
        return [r.text for r in results]
