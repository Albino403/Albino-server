"""OpenAI 번역기. 문장 묶음을 JSON 배열로 보내고, 같은 길이의 JSON 배열로 받는다 (TRN-01)."""

import json
import logging

import openai
from openai import AsyncOpenAI

from app.core.errors import AppError
from app.services.translation.base import AUTO, TranslationContentError, TranslationOutput

# 재시도해도 낫지 않는 오류 (키 오류, 권한 없음, 없는 모델). 서버를 다시 켤 때까지 ready=False
_FATAL = (openai.AuthenticationError, openai.PermissionDeniedError, openai.NotFoundError)
# 이 묶음의 내용 때문에 난 오류. 문장을 나눠 보내면 나머지는 번역된다 (ERR-03)
_CONTENT = (
    openai.BadRequestError,
    openai.UnprocessableEntityError,
    openai.ContentFilterFinishReasonError,
    openai.LengthFinishReasonError,
    openai.APIResponseValidationError,
)

logger = logging.getLogger("albino.translation")

# 없는 코드는 코드 그대로 넣는다 (모델이 ISO 코드도 알아듣는다)
_LANG_NAMES = {
    "en": "English",
    "ja": "Japanese",
    "ko": "Korean",
    "zh": "Chinese",
    "fr": "French",
    "de": "German",
    "es": "Spanish",
    "it": "Italian",
    "pt": "Portuguese",
    "ru": "Russian",
}

_MODE_HINTS = {
    "general": "",
    "game": "The text comes from a video game UI or dialogue. Keep it short and natural.",
    "education": "The text comes from educational material. Prefer clear, standard wording.",
}

_SCHEMA = {
    "type": "json_schema",
    "json_schema": {
        "name": "translations",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {"translations": {"type": "array", "items": {"type": "string"}}},
            "required": ["translations"],
            "additionalProperties": False,
        },
    },
}

# 고유명사도 함께 받는 스키마 (세션 용어 기억, TRN-07)
_SCHEMA_WITH_TERMS = {
    "type": "json_schema",
    "json_schema": {
        "name": "translations_with_terms",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "translations": {"type": "array", "items": {"type": "string"}},
                "terms": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "source": {"type": "string"},
                            "target": {"type": "string"},
                        },
                        "required": ["source", "target"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["translations", "terms"],
            "additionalProperties": False,
        },
    },
}

_TERMS_INSTRUCTION = (
    'Also list in "terms" every proper noun (names of people, places, items, skills) '
    "you translated, with its translation exactly as used."
)


def build_instructions(source_language: str, target_language: str, mode: str) -> str:
    tgt = _LANG_NAMES.get(target_language, target_language)
    if source_language == AUTO:
        # 원본 언어를 정하지 않으면 모델이 문장마다 판별한다 (#131)
        what = "string (detect its language)"
    else:
        what = f"{_LANG_NAMES.get(source_language, source_language)} string"
    return (
        f"Translate each {what} in the user's JSON array into natural {tgt}. "
        "The strings are text captured from a screen (menus, signs, dialogue, subtitles). "
        'Return JSON {"translations": [...]} with exactly one translation per input string, '
        "in the same order. Do not merge, split, explain, or add quotes. "
        "Keep proper nouns consistent. " + _MODE_HINTS.get(mode, "")
    ).strip()


def context_messages(context: list[str] | None) -> list[dict]:
    """직전 문장을 참고용으로만 보낸다 (TRN-04). 번역 대상과 섞이지 않게 따로 둔다."""
    if not context:
        return []
    return [
        {
            "role": "system",
            "content": "Earlier lines on the same screen, for context only. Do not translate "
            "them or include them in the output: " + json.dumps(context, ensure_ascii=False),
        }
    ]


def terms_messages(terms: dict[str, str] | None) -> list[dict]:
    """반드시 지킬 용어 번역 (세션 고유명사, 사용자 용어집)."""
    if not terms:
        return []
    return [
        {
            "role": "system",
            "content": "Always translate these terms exactly like this: "
            + json.dumps(terms, ensure_ascii=False),
        }
    ]


class OpenAITranslator:
    provider = "openai"

    def __init__(
        self,
        api_key: str,
        model: str,
        timeout_s: float = 2.0,
        client: object | None = None,
    ) -> None:
        """client 는 테스트에서 가짜를 넣을 때만 쓴다.

        재시도는 service.call_translator 가 맡으므로 SDK 자체 재시도는 끈다 (중복되면 지연이 몇 배).
        """
        self.model = model
        self._client = client or AsyncOpenAI(api_key=api_key, timeout=timeout_s, max_retries=0)
        self.last_usage: dict[str, int] = {}
        self.broken: str | None = None

    @property
    def ready(self) -> bool:
        return self.broken is None

    def _fail(self, exc: Exception) -> AppError:
        if isinstance(exc, openai.APITimeoutError):
            return AppError(504, "TIMEOUT", "openai: timeout")
        if isinstance(exc, _CONTENT):
            return TranslationContentError(f"openai: {type(exc).__name__}")
        if isinstance(exc, _FATAL):
            self.broken = type(exc).__name__
            logger.error("openai disabled: %s", self.broken)
        return AppError(503, "PROVIDER_UNAVAILABLE", f"openai: {type(exc).__name__}")

    async def check(self) -> None:
        """시작할 때 키와 모델 이름 확인 (번역 비용 없음). 키·모델 오류면 ready=False."""
        try:
            await self._client.models.retrieve(self.model)
        except openai.OpenAIError as exc:
            self._fail(exc)
            logger.warning("openai check failed: %s", type(exc).__name__)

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
        # glossary 의 관련 항목은 terms 로 함께 와서 프롬프트에 들어간다
        out = await self._complete(
            texts, source_language, target_language, mode, context, terms, learn=False
        )
        return out.texts

    async def translate_learning_terms(
        self,
        texts: list[str],
        source_language: str,
        target_language: str,
        mode: str,
        context: list[str] | None = None,
        terms: dict[str, str] | None = None,
        glossary: dict[str, str] | None = None,
    ) -> TranslationOutput:
        return await self._complete(
            texts, source_language, target_language, mode, context, terms, learn=True
        )

    async def _complete(
        self,
        texts: list[str],
        source_language: str,
        target_language: str,
        mode: str,
        context: list[str] | None,
        terms: dict[str, str] | None,
        learn: bool,
    ) -> TranslationOutput:
        if not texts:
            return TranslationOutput([])
        if self.broken:
            # 키 오류 등으로 꺼진 상태면 공급자를 다시 부르지 않는다
            raise AppError(503, "PROVIDER_UNAVAILABLE", f"openai: {self.broken}")
        try:
            response = await self._client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": build_instructions(source_language, target_language, mode)
                        + (" " + _TERMS_INSTRUCTION if learn else ""),
                    },
                    *terms_messages(terms),
                    *context_messages(context),
                    {"role": "user", "content": json.dumps(texts, ensure_ascii=False)},
                ],
                response_format=_SCHEMA_WITH_TERMS if learn else _SCHEMA,
            )
        except openai.OpenAIError as exc:
            raise self._fail(exc) from exc

        usage = getattr(response, "usage", None)
        self.last_usage = {
            "input_tokens": getattr(usage, "prompt_tokens", 0) or 0,
            "output_tokens": getattr(usage, "completion_tokens", 0) or 0,
        }

        try:
            body = json.loads(response.choices[0].message.content)
            translations = body["translations"]
        except (TypeError, KeyError, json.JSONDecodeError) as exc:
            raise TranslationContentError("openai: invalid response") from exc
        if (
            not isinstance(translations, list)
            or len(translations) != len(texts)
            or not all(isinstance(t, str) for t in translations)
        ):
            got = len(translations) if isinstance(translations, list) else "invalid"
            raise TranslationContentError(f"openai: expected {len(texts)} translations, got {got}")
        new_terms = {}
        if learn:
            for item in body.get("terms") or []:
                if isinstance(item, dict) and item.get("source") and item.get("target"):
                    new_terms[str(item["source"])] = str(item["target"])
        return TranslationOutput(translations, new_terms)
