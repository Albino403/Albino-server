"""실제 번역기 연결 (#4): 공급자 선택, 키 오류, 시작 시 확인, /health, 캐시. 실제 API 는 안 부름."""

import asyncio
from types import SimpleNamespace

import deepl
import httpx
import openai
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.errors import AppError
from app.main import check_translator, create_app
from app.services.translation import create_translator
from app.services.translation.base import UnavailableTranslator
from app.services.translation.deepl_translator import DeepLTranslator
from app.services.translation.mock import MockTranslator
from app.services.translation.openai_translator import OpenAITranslator
from app.services.translation.service import RetryPolicy, call_translator

API = "/api/v1"


def settings(**update):
    return get_settings().model_copy(update={"mock_mode": False, **update})


def run(coro):
    return asyncio.run(coro)


class FakeDeepL:
    def __init__(self, error: Exception | None = None, usage_error: Exception | None = None):
        self.error = error
        self.usage_error = usage_error
        self.calls = 0

    def translate_text(self, text, source_lang=None, target_lang=None, context=None):
        self.calls += 1
        if self.error:
            raise self.error
        return [SimpleNamespace(text=f"KO:{t}", billed_characters=len(t)) for t in text]

    def get_usage(self):
        if self.usage_error:
            raise self.usage_error
        return SimpleNamespace()


def openai_status_error(cls, status: int):
    request = httpx.Request("GET", "https://api.openai.com/v1/models/m")
    return cls("error", response=httpx.Response(status, request=request), body=None)


def fake_openai(retrieve_error: Exception | None = None, create_error: Exception | None = None):
    async def retrieve(model):
        if retrieve_error:
            raise retrieve_error
        return SimpleNamespace(id=model)

    async def create(**kwargs):
        raise create_error

    return SimpleNamespace(
        models=SimpleNamespace(retrieve=retrieve),
        chat=SimpleNamespace(completions=SimpleNamespace(create=create)),
    )


# ---------- 공급자 선택 ----------


def test_mock_mode_uses_mock():
    assert isinstance(create_translator(settings(mock_mode=True)), MockTranslator)


@pytest.mark.parametrize("provider", ["deepl", "openai"])
def test_missing_key_is_unavailable(provider):
    translator = create_translator(
        settings(translator_provider=provider, deepl_api_key="", openai_api_key="")
    )
    assert isinstance(translator, UnavailableTranslator)
    assert translator.provider == provider
    assert translator.ready is False


def test_unknown_provider_is_unavailable():
    assert isinstance(
        create_translator(settings(translator_provider="papago")), UnavailableTranslator
    )


def test_deepl_selected_with_key():
    translator = create_translator(settings(translator_provider="deepl", deepl_api_key="k:fx"))
    assert isinstance(translator, DeepLTranslator)
    assert translator.ready is True


def test_openai_selected_with_key_and_sdk_retries_off():
    translator = create_translator(
        settings(
            translator_provider="openai",
            openai_api_key="sk-test",
            openai_model="test-model",
            translation_timeout_seconds=1.5,
        )
    )
    assert isinstance(translator, OpenAITranslator)
    assert translator.model == "test-model"
    # 재시도는 call_translator 가 맡는다
    assert translator._client.max_retries == 0
    assert translator._client.timeout == 1.5


# ---------- 키 오류 → ready=False ----------


def test_deepl_auth_error_disables_translator():
    translator = DeepLTranslator("k", client=FakeDeepL(error=deepl.AuthorizationException("bad")))
    with pytest.raises(AppError) as exc:
        run(translator.translate(["hi"], "en", "ko", "general"))
    assert exc.value.code == "PROVIDER_UNAVAILABLE"
    assert "bad" not in exc.value.message  # 공급자 응답 원문은 넣지 않는다
    assert translator.ready is False


def test_disabled_translator_does_not_call_provider_again():
    fake = FakeDeepL(error=deepl.AuthorizationException("bad"))
    translator = DeepLTranslator("k", client=fake)
    for _ in range(3):
        with pytest.raises(AppError):
            run(translator.translate(["hi"], "en", "ko", "general"))
    assert fake.calls == 1


def test_deepl_transient_error_keeps_ready():
    translator = DeepLTranslator("k", client=FakeDeepL(error=deepl.ConnectionException("net")))
    with pytest.raises(AppError):
        run(translator.translate(["hi"], "en", "ko", "general"))
    assert translator.ready is True


def test_openai_auth_error_disables_translator():
    client = fake_openai(create_error=openai_status_error(openai.AuthenticationError, 401))
    translator = OpenAITranslator("k", "m", client=client)
    with pytest.raises(AppError) as exc:
        run(translator.translate(["hi"], "en", "ko", "general"))
    assert exc.value.status_code == 503
    assert translator.ready is False


def test_retry_stops_once_translator_is_disabled():
    fake = FakeDeepL(error=deepl.AuthorizationException("bad"))
    translator = DeepLTranslator("k", client=fake)
    policy = RetryPolicy(timeout_seconds=1, max_retries=2, base_delay_seconds=0)
    with pytest.raises(AppError):
        run(call_translator(translator, ["hi"], "en", "ko", "general", policy))
    assert fake.calls == 1


# ---------- 시작 시 확인 ----------


def test_deepl_check_with_bad_key():
    translator = DeepLTranslator(
        "k", client=FakeDeepL(usage_error=deepl.AuthorizationException("x"))
    )
    run(translator.check())
    assert translator.ready is False


def test_deepl_check_network_failure_keeps_ready():
    translator = DeepLTranslator("k", client=FakeDeepL(usage_error=deepl.ConnectionException("x")))
    run(translator.check())
    assert translator.ready is True


def test_openai_check_unknown_model():
    client = fake_openai(retrieve_error=openai_status_error(openai.NotFoundError, 404))
    translator = OpenAITranslator("k", "no-such-model", client=client)
    run(translator.check())
    assert translator.ready is False


def test_openai_check_ok():
    translator = OpenAITranslator("k", "m", client=fake_openai())
    run(translator.check())
    assert translator.ready is True


def test_check_translator_never_raises():
    class Exploding:
        async def check(self):
            raise RuntimeError("boom")

    run(check_translator(Exploding()))
    run(check_translator(MockTranslator()))  # check 가 없으면 건너뜀


# ---------- API ----------


def test_health_reflects_disabled_translator():
    with TestClient(create_app()) as client:
        translator = DeepLTranslator("k", client=FakeDeepL())
        translator.broken = "AuthorizationException"
        client.app.state.translator = translator
        body = client.get(f"{API}/health").json()
    assert body["translator"] == {"ready": False, "provider": "deepl"}
    assert body["status"] == "degraded"


def test_real_translator_through_api_uses_cache():
    fake = FakeDeepL()
    body = {
        "requestId": "r1",
        "sourceLanguage": "en",
        "targetLanguage": "ko",
        "items": [{"id": "b1", "text": "New Game"}],
    }
    with TestClient(create_app()) as client:
        client.app.state.translator = DeepLTranslator("k", client=fake)
        first = client.post(f"{API}/translations", json=body).json()
        second = client.post(f"{API}/translations", json=body).json()
    assert first["provider"] == "deepl"
    assert first["items"][0] == {
        "id": "b1",
        "translatedText": "KO:New Game",
        "cached": False,
        "error": None,
    }
    assert second["items"][0]["cached"] is True
    assert fake.calls == 1
