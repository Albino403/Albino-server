from typing import Protocol

from app.core.errors import AppError


class Translator(Protocol):
    """번역기 인터페이스. DeepL, OpenAI, Mock 구현을 바꿔 끼울 수 있다."""

    provider: str

    @property
    def ready(self) -> bool: ...

    async def translate(
        self,
        texts: list[str],
        source_language: str,
        target_language: str,
        mode: str,
        context: list[str] | None = None,
    ) -> list[str]:
        """texts 와 같은 순서·길이로 번역 결과를 반환한다.

        mode: general | game | education 번역 스타일 (TRN-06)
        context: 번역하지 않고 참고만 하는 직전 문장들 (TRN-04). 문맥이 있을 때만 넘어온다.
        """
        ...


class UnavailableTranslator:
    def __init__(self, provider: str) -> None:
        self.provider = provider

    @property
    def ready(self) -> bool:
        return False

    async def translate(
        self,
        texts: list[str],
        source_language: str,
        target_language: str,
        mode: str,
        context: list[str] | None = None,
    ) -> list[str]:
        raise AppError(
            503, "PROVIDER_UNAVAILABLE", f"translator '{self.provider}' is not available"
        )
