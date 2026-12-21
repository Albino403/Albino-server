import asyncio

import pytest

from app.core.errors import AppError
from app.services.translation import service
from app.services.translation.base import UnavailableTranslator
from app.services.translation.service import RetryPolicy, call_translator

POLICY = RetryPolicy(timeout_seconds=0.05, max_retries=2, base_delay_seconds=0.2)


class FlakyTranslator:
    """앞의 n 번은 정해 둔 방식으로 실패하고, 그 다음부터 성공한다."""

    provider = "flaky"
    ready = True

    def __init__(self, failures: list[str]) -> None:
        self.failures = failures
        self.calls = 0

    async def translate(self, texts, source_language, target_language, mode):
        self.calls += 1
        if self.calls <= len(self.failures):
            kind = self.failures[self.calls - 1]
            if kind == "503":
                raise AppError(503, "PROVIDER_UNAVAILABLE", "down")
            if kind == "slow":
                await asyncio.Event().wait()  # 끝나지 않음, wait_for 가 취소
            if kind == "400":
                raise AppError(400, "INVALID_REQUEST", "bad")
        return [f"[ko] {t}" for t in texts]


@pytest.fixture
def sleeps(monkeypatch) -> list[float]:
    """재시도 대기를 실제로 기다리지 않고 기록만 한다."""
    recorded: list[float] = []

    async def fake_sleep(delay: float) -> None:
        recorded.append(delay)

    monkeypatch.setattr(service.asyncio, "sleep", fake_sleep)
    return recorded


def run(translator) -> list[str]:
    return asyncio.run(call_translator(translator, ["Hi"], "en", "ko", "general", POLICY))


def test_succeeds_without_retry(sleeps):
    translator = FlakyTranslator([])
    assert run(translator) == ["[ko] Hi"]
    assert translator.calls == 1
    assert sleeps == []


def test_retries_transient_errors_with_backoff(sleeps):
    translator = FlakyTranslator(["503", "503"])
    assert run(translator) == ["[ko] Hi"]
    assert translator.calls == 3
    assert sleeps == [0.2, 0.4]


def test_gives_up_after_max_retries(sleeps):
    translator = FlakyTranslator(["503", "503", "503"])
    with pytest.raises(AppError) as exc:
        run(translator)
    assert (exc.value.status_code, exc.value.code) == (503, "PROVIDER_UNAVAILABLE")
    assert translator.calls == 3


def test_timeout_is_retried_then_504(sleeps):
    translator = FlakyTranslator(["slow", "slow", "slow"])
    with pytest.raises(AppError) as exc:
        run(translator)
    assert (exc.value.status_code, exc.value.code) == (504, "TIMEOUT")
    assert translator.calls == 3


def test_timeout_then_success(sleeps):
    translator = FlakyTranslator(["slow"])
    assert run(translator) == ["[ko] Hi"]
    assert sleeps == [0.2]


def test_non_transient_error_is_not_retried(sleeps):
    translator = FlakyTranslator(["400"])
    with pytest.raises(AppError) as exc:
        run(translator)
    assert exc.value.status_code == 400
    assert translator.calls == 1
    assert sleeps == []


def test_unconfigured_translator_fails_fast(sleeps):
    with pytest.raises(AppError) as exc:
        run(UnavailableTranslator("deepl"))
    assert exc.value.code == "PROVIDER_UNAVAILABLE"
    assert sleeps == []
