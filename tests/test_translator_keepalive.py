"""번역기 연결 유지 (#121). 실제 DeepL 은 부르지 않는다."""

import asyncio
import time
from types import SimpleNamespace

import deepl
import pytest
from fastapi.testclient import TestClient

from app import main
from app.core.config import get_settings
from app.services.translation import keepalive
from app.services.translation.deepl_translator import DeepLTranslator
from app.services.translation.keepalive import is_active, keep_translator_alive
from app.services.translation.mock import MockTranslator


class FakeTranslator:
    """keep_alive 호출 수만 센다."""

    provider = "fake"
    ready = True

    def __init__(self, last_used: float | None = None, error: Exception | None = None):
        self.last_used = last_used
        self.error = error
        self.pings = 0

    async def keep_alive(self) -> None:
        self.pings += 1
        if self.error:
            raise self.error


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


# ---------- 활동 여부 ----------


def test_active_within_window_after_last_translation():
    assert is_active(last_used=100.0, started=0.0, now=350.0, window=300.0)


def test_inactive_after_window():
    assert not is_active(last_used=100.0, started=0.0, now=401.0, window=300.0)


def test_server_start_counts_as_activity_until_first_translation():
    # 시작 직후 앱이 붙기 전에도 연결을 살려 둔다
    assert is_active(last_used=None, started=1000.0, now=1200.0, window=300.0)
    assert not is_active(last_used=None, started=1000.0, now=1301.0, window=300.0)


# ---------- 루프 ----------


def test_pings_every_interval_while_active():
    async def body():
        translator = FakeTranslator(last_used=time.monotonic())
        await run_for(keep_translator_alive(translator, interval=0.01), 0.1)
        assert translator.pings >= 3

    asyncio.run(body())


def test_no_ping_when_idle_longer_than_window():
    async def body():
        now = 1000.0
        translator = FakeTranslator(last_used=now - 301)
        # 시작 시각도 오래전으로 맞춘다
        times = iter([now - 400] + [now] * 1000)
        loop = keep_translator_alive(
            translator, interval=0.01, window=300, clock=lambda: next(times)
        )
        await run_for(loop, 0.1)
        assert translator.pings == 0

    asyncio.run(body())


def test_failure_is_logged_and_loop_continues(caplog):
    async def body():
        translator = FakeTranslator(last_used=time.monotonic(), error=RuntimeError("network"))
        await run_for(keep_translator_alive(translator, interval=0.01), 0.1)
        assert translator.pings >= 2
        assert "keep-alive failed: RuntimeError" in caplog.text

    asyncio.run(body())


def test_slow_ping_times_out_and_loop_continues(monkeypatch):
    async def body():
        monkeypatch.setattr(keepalive, "PING_TIMEOUT_SECONDS", 0.01)
        translator = SlowTranslator(last_used=time.monotonic())
        await run_for(keep_translator_alive(translator, interval=0.01), 0.15)
        assert translator.pings >= 2

    asyncio.run(body())


def test_returns_immediately_without_keep_alive_or_when_disabled():
    async def body():
        # mock(·OpenAI)은 keep_alive 가 없어 바로 끝난다
        await asyncio.wait_for(keep_translator_alive(MockTranslator(), interval=0.01), 1)
        translator = FakeTranslator(last_used=time.monotonic())
        await asyncio.wait_for(keep_translator_alive(translator, interval=0), 1)
        assert translator.pings == 0

    asyncio.run(body())


# ---------- DeepL ----------


def test_deepl_keep_alive_uses_usage_not_translation():
    async def body():
        client = FakeDeepLClient()
        translator = DeepLTranslator("key", client=client)
        await translator.keep_alive()
        assert (client.usage_calls, client.translate_calls) == (1, 0)
        # 연결 유지 호출은 "최근에 번역함" 으로 치지 않는다 (안 그러면 영원히 계속 부른다)
        assert translator.last_used is None

    asyncio.run(body())


def test_deepl_translate_records_last_used():
    async def body():
        translator = DeepLTranslator("key", client=FakeDeepLClient())
        before = time.monotonic()
        await translator.translate(["OK"], "en", "ko", "general")
        assert translator.last_used is not None and translator.last_used >= before

    asyncio.run(body())


def test_deepl_keep_alive_network_error_keeps_ready():
    async def body():
        client = FakeDeepLClient(usage_error=deepl.ConnectionException("down"))
        translator = DeepLTranslator("key", client=client)
        await translator.keep_alive()
        assert translator.ready

    asyncio.run(body())


# ---------- 서버 lifespan ----------


@pytest.fixture
def keepalive_app(monkeypatch):
    translator = FakeTranslator(last_used=time.monotonic())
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
