"""번역기 연결 유지 (#121, #123). 실제 DeepL 은 부르지 않는다."""

import asyncio
import logging
import time
from types import SimpleNamespace

import deepl
import pytest
from fastapi.testclient import TestClient

from app import main
from app.core.config import get_settings
from app.core.errors import AppError
from app.services.translation import keepalive
from app.services.translation.deepl_translator import DeepLTranslator
from app.services.translation.keepalive import keep_translator_alive
from app.services.translation.mock import MockTranslator


class FakeTranslator:
    """keep_alive 호출 수만 센다. errors 를 앞에서부터 하나씩 던진다 (None 이면 성공)."""

    provider = "fake"
    ready = True

    def __init__(self, errors: list[Exception | None] | None = None):
        self.errors = list(errors or [])
        self.pings = 0

    async def keep_alive(self) -> None:
        self.pings += 1
        if self.errors and (error := self.errors.pop(0)):
            raise error


class SlowTranslator(FakeTranslator):
    async def keep_alive(self) -> None:
        self.pings += 1
        await asyncio.sleep(10)


class FakeDeepLClient:
    def __init__(self, usage_error: Exception | None = None):
        self.usage_calls = 0
        self.translate_calls = 0
        self.usage_error = usage_error

    def get_usage(self):
        self.usage_calls += 1
        if self.usage_error:
            raise self.usage_error

    def translate_text(self, text, **kwargs):
        self.translate_calls += 1
        return [SimpleNamespace(text=f"KO:{t}", billed_characters=len(t)) for t in text]


async def run_for(coro, seconds: float) -> None:
    """연결 유지 루프를 잠깐 돌리고 취소한다."""
    task = asyncio.create_task(coro)
    await asyncio.sleep(seconds)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


# ---------- 루프 ----------


def test_pings_every_interval_even_without_translations():
    # 번역 요청이 한 번도 없어도 계속 연결을 살려 둔다 (#123)
    translator = FakeTranslator()
    asyncio.run(run_for(keep_translator_alive(translator, interval=0.01), 0.1))
    assert translator.pings >= 3


def test_failure_is_logged_once_and_recovery_is_logged(caplog):
    caplog.set_level(logging.INFO, logger="albino.translation")
    translator = FakeTranslator(errors=[RuntimeError("down")] * 3 + [None])
    asyncio.run(run_for(keep_translator_alive(translator, interval=0.01), 0.15))
    assert translator.pings >= 5
    # 연속 실패는 경고 한 번, 회복은 한 번
    assert caplog.text.count("keep-alive failed: RuntimeError") == 1
    assert caplog.text.count("keep-alive recovered") == 1


def test_slow_ping_times_out_and_loop_continues(monkeypatch):
    monkeypatch.setattr(keepalive, "PING_TIMEOUT_SECONDS", 0.01)
    translator = SlowTranslator()
    asyncio.run(run_for(keep_translator_alive(translator, interval=0.01), 0.15))
    assert translator.pings >= 2


def test_returns_immediately_without_keep_alive_or_when_disabled():
    async def body():
        # mock(·OpenAI)은 keep_alive 가 없어 바로 끝난다
        await asyncio.wait_for(keep_translator_alive(MockTranslator(), interval=0.01), 1)
        translator = FakeTranslator()
        await asyncio.wait_for(keep_translator_alive(translator, interval=0), 1)
        assert translator.pings == 0

    asyncio.run(body())


# ---------- DeepL ----------


def test_deepl_keep_alive_uses_usage_not_translation():
    client = FakeDeepLClient()
    asyncio.run(DeepLTranslator("key", client=client).keep_alive())
    assert (client.usage_calls, client.translate_calls) == (1, 0)


def test_deepl_keep_alive_network_error_raises_and_keeps_ready():
    client = FakeDeepLClient(usage_error=deepl.ConnectionException("down"))
    translator = DeepLTranslator("key", client=client)
    with pytest.raises(AppError):
        asyncio.run(translator.keep_alive())
    assert translator.ready


def test_deepl_keep_alive_auth_error_disables_translator():
    client = FakeDeepLClient(usage_error=deepl.AuthorizationException("bad key"))
    translator = DeepLTranslator("key", client=client)
    with pytest.raises(AppError):
        asyncio.run(translator.keep_alive())
    assert not translator.ready


# ---------- 서버 lifespan ----------


@pytest.fixture
def keepalive_app(monkeypatch):
    translator = FakeTranslator()
    monkeypatch.setattr(main, "create_translator", lambda settings: translator)
    monkeypatch.setenv("TRANSLATOR_KEEPALIVE_SECONDS", "0.01")
    get_settings.cache_clear()
    yield main.create_app(), translator
    get_settings.cache_clear()


def test_server_runs_keep_alive_and_stops_on_shutdown(keepalive_app):
    app, translator = keepalive_app
    with TestClient(app):
        time.sleep(0.1)
        assert translator.pings >= 1
    stopped_at = translator.pings
    time.sleep(0.05)
    assert translator.pings == stopped_at
