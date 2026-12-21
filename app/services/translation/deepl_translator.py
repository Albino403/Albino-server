"""DeepL 번역기. 여러 문장을 한 번의 요청으로 묶어 번역한다 (TRN-01)."""

import deepl
from fastapi.concurrency import run_in_threadpool

from app.core.errors import AppError

# 우리 언어 코드 → DeepL 언어 코드
_SOURCE = {"en": "EN"}
_TARGET = {"ko": "KO"}


class DeepLTranslator:
    provider = "deepl"

    def __init__(self, api_key: str, timeout_s: float = 10.0, client: object | None = None) -> None:
        """client 는 테스트에서 가짜를 넣을 때만 쓴다."""
        self._client = client or deepl.DeepLClient(api_key, timeout_s=timeout_s, max_retries=2)
        self.last_usage: dict[str, int] = {}

    @property
    def ready(self) -> bool:
        return True

    async def translate(
        self, texts: list[str], source_language: str, target_language: str, mode: str
    ) -> list[str]:
        if not texts:
            return []
        try:
            results = await run_in_threadpool(
                self._client.translate_text,
                texts,
                source_lang=_SOURCE.get(source_language, source_language.upper()),
                target_lang=_TARGET.get(target_language, target_language.upper()),
            )
        except deepl.DeepLException as exc:
            raise AppError(503, "PROVIDER_UNAVAILABLE", f"deepl: {exc}") from exc

        if not isinstance(results, list):
            results = [results]
        self.last_usage = {
            "billed_characters": sum(r.billed_characters or 0 for r in results),
        }
        return [r.text for r in results]
