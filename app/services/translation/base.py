from dataclasses import dataclass, field
from typing import Protocol

from app.core.errors import AppError

# 원본 언어를 정하지 않고 번역기가 판별하게 할 때 쓰는 코드 (#131).
# 요청의 sourceLanguage=auto 와 같은 값이다
AUTO = "auto"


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

        source_language: 원본 언어 코드. AUTO 면 번역기가 문장마다 판별한다 (#131)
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


class TranslationContentError(AppError):
    """공급자는 살아 있는데 이 묶음의 응답 내용이 잘못된 경우 (ERR-03).

    예: 결과 개수가 다름, 형식이 잘못됨, 특정 문장 때문에 입력을 거절함, 출력이 너무 김.
    번역 서비스가 묶음을 반으로 나눠 다시 보내 실패한 문장만 골라낸다.
    네트워크·시간 초과·서버 장애는 이 오류가 아니다 (나눠 보내도 다 실패하므로 그대로 503/504).
    """

    def __init__(self, message: str) -> None:
        super().__init__(503, "PROVIDER_UNAVAILABLE", message)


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
