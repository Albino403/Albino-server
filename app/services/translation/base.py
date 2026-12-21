from dataclasses import dataclass, field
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
        terms: dict[str, str] | None = None,
        glossary: dict[str, str] | None = None,
    ) -> list[str]:
        """texts 와 같은 순서·길이로 번역 결과를 반환한다.

        mode: general | game | education 번역 스타일 (TRN-06)
        context: 번역하지 않고 참고만 하는 직전 문장들 (TRN-04). 문맥이 있을 때만 넘어온다.
        terms: 꼭 지킬 용어 번역 {원문: 번역} (세션 고유명사 TRN-07, 사용자 용어집 TRN-08).
               용어가 있을 때만 넘어온다.
        glossary: 사용자 용어집 전체 {원문: 번역} (TRN-08). 관련 항목은 terms 에도 들어 있다.
               공급자 용어집 기능으로 강제할 수 있는 번역기(DeepL)만 쓰고, 나머지는 무시해도 된다.
        """
        ...


@dataclass
class TranslationOutput:
    texts: list[str]
    # 번역하면서 새로 찾은 고유명사 {원문: 번역}
    new_terms: dict[str, str] = field(default_factory=dict)


class TermLearningTranslator(Translator, Protocol):
    """번역하면서 고유명사 번역도 함께 알려주는 번역기 (선택 구현, 지금은 OpenAI)."""

    async def translate_learning_terms(
        self,
        texts: list[str],
        source_language: str,
        target_language: str,
        mode: str,
        context: list[str] | None = None,
        terms: dict[str, str] | None = None,
        glossary: dict[str, str] | None = None,
    ) -> TranslationOutput: ...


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
        terms: dict[str, str] | None = None,
        glossary: dict[str, str] | None = None,
    ) -> list[str]:
        raise AppError(
            503, "PROVIDER_UNAVAILABLE", f"translator '{self.provider}' is not available"
        )
