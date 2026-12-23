"""요청 하나의 번역 전체 상한과 화면 번역의 원문 유지 (#64, NFR-01). 실제 API 는 부르지 않는다."""

import asyncio
import time

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.main import create_app
from app.services.cache import TranslationCache
from app.services.translation.base import TranslationContentError
from app.services.translation.service import (
    RetryPolicy,
    call_translator,
    translate_auto,
    translate_with_cache,
)

API = "/api/v1"
# 시간 측정 여유 (CI 의 느린 Windows 러너에서도 흔들리지 않게 넉넉히)
SLACK = 0.5


def run(coro):
    return asyncio.run(coro)


def policy(deadline_in: float | None, **kw) -> RetryPolicy:
    deadline = None if deadline_in is None else time.monotonic() + deadline_in
    return RetryPolicy(deadline=deadline, **kw)


class Hanging:
    """응답하지 않는 번역기."""

    provider = "hanging"
    ready = True

    def __init__(self) -> None:
        self.calls = 0

    async def translate(self, texts, source, target, mode, **kw):
        self.calls += 1
        await asyncio.Event().wait()


class Down:
    """처음 failures 번은 503, 그 뒤로는 번역한다."""

    provider = "down"
    ready = True

    def __init__(self, failures: int = 99) -> None:
        self.failures = failures
        self.calls = 0

    async def translate(self, texts, source, target, mode, **kw):
        self.calls += 1
        if self.calls <= self.failures:
            raise AppError(503, "PROVIDER_UNAVAILABLE", "down")
        return [f"KO:{t}" for t in texts]


class SlowPicky:
    """매번 조금 기다리고, 2문장 이상 묶음은 내용 오류 → 나눠 보내기를 끝까지 하게 만든다."""

    provider = "slow-picky"
    ready = True

    def __init__(self, delay: float) -> None:
        self.delay = delay
        self.calls = 0

    async def translate(self, texts, source, target, mode, **kw):
        self.calls += 1
        await asyncio.sleep(self.delay)
        if len(texts) > 1:
            raise TranslationContentError("bad batch")
        return [f"KO:{t}" for t in texts]


def timed(coro):
    start = time.perf_counter()
    try:
        return run(coro), time.perf_counter() - start
    except AppError as exc:
        return exc, time.perf_counter() - start


# --- RetryPolicy / 재시도 ---


def test_from_settings_starts_deadline_now():
    settings = Settings(translation_deadline_seconds=1.5)
    before = time.monotonic()
    p = RetryPolicy.from_settings(settings)
    assert p.deadline is not None
    assert before + 1.5 <= p.deadline <= time.monotonic() + 1.5
    # Windows 는 monotonic 해상도가 ~15ms 라 시계가 그대로면 (t + 1.5) - t 를 계산한다.
    # 부동소수 오차로 1.5 를 아주 조금 넘을 수 있어 여유를 둔다 (#87)
    assert 1.4 < p.remaining() <= 1.5 + 1e-6


def test_no_deadline_means_unbounded():
    assert RetryPolicy().remaining() == float("inf")


def test_call_timeout_is_cut_to_remaining_time():
    translator = Hanging()
    p = policy(0.1, timeout_seconds=5, max_retries=3)
    err, elapsed = timed(call_translator(translator, ["Hi"], "en", "ko", "general", p))
    assert (err.status_code, err.code) == (504, "TIMEOUT")
    assert elapsed < 0.1 + SLACK
    assert translator.calls == 1  # 남은 시간이 없어 재시도하지 않음


def test_no_retry_when_backoff_would_pass_deadline():
    translator = Down()
    p = policy(0.1, timeout_seconds=1, max_retries=3, base_delay_seconds=0.2)
    err, elapsed = timed(call_translator(translator, ["Hi"], "en", "ko", "general", p))
    assert err.code == "PROVIDER_UNAVAILABLE"
    assert translator.calls == 1
    assert elapsed < 0.2  # 0.2초 대기도 하지 않았다


def test_retry_when_time_is_left():
    translator = Down(failures=1)
    p = policy(5, timeout_seconds=1, max_retries=1, base_delay_seconds=0.01)
    assert run(call_translator(translator, ["Hi"], "en", "ko", "general", p)) == ["KO:Hi"]
    assert translator.calls == 2


def test_deadline_already_passed_does_not_call():
    translator = Down(failures=0)
    p = policy(-1)
    err, _ = timed(call_translator(translator, ["Hi"], "en", "ko", "general", p))
    assert (err.status_code, err.code) == (504, "TIMEOUT")
    assert translator.calls == 0


def test_splitting_stops_at_deadline():
    """내용 오류로 반씩 나눠 보내도 상한을 넘기지 않는다 (16문장 → 왕복 5번 = 0.5초 걸릴 일)."""
    translator = SlowPicky(delay=0.1)
    texts = [f"t{i}" for i in range(16)]
    p = policy(0.25, timeout_seconds=1, max_retries=0)
    result, elapsed = timed(
        translate_with_cache(translator, TranslationCache(100), texts, "en", "ko", "general", p)
    )
    assert isinstance(result, AppError) and result.code == "TIMEOUT"
    assert elapsed < 0.25 + SLACK


def test_auto_language_groups_share_deadline():
    """언어별로 차례차례 번역해도 상한은 요청 전체에 하나."""
    translator = Hanging()
    p = policy(0.1, timeout_seconds=1, max_retries=0)
    (results, _), elapsed = timed(
        translate_auto(
            translator,
            TranslationCache(10),
            ["Hello", "Bonjour"],
            ["en", "fr"],
            ("en", "fr"),
            "ko",
            "general",
            p,
            keep_original_on_failure=True,
        )
    )
    assert [r.error for r in results] == ["TIMEOUT", "TIMEOUT"]
    assert translator.calls == 1  # 두 번째 언어는 부르지도 않음
    assert elapsed < 0.1 + SLACK


# --- 원문 유지 (keep_original_on_failure) ---


def test_keep_original_returns_cached_and_marks_rest():
    cache = TranslationCache(10)
    cache.set(cache.key("Cached", "en", "ko", "general"), "캐시됨")
    results, _ = run(
        translate_with_cache(
            Down(),
            cache,
            ["Cached", "New"],
            "en",
            "ko",
            "general",
            policy(5, max_retries=0),
            keep_original_on_failure=True,
        )
    )
    assert [(r.text, r.cached, r.error) for r in results] == [
        ("캐시됨", True, None),
        (None, False, "PROVIDER_UNAVAILABLE"),
    ]


def test_failed_texts_are_not_cached():
    cache = TranslationCache(10)
    args = (cache, ["New"], "en", "ko", "general", policy(5, max_retries=0))
    run(translate_with_cache(Down(), *args, keep_original_on_failure=True))
    results, _ = run(translate_with_cache(Down(failures=0), *args))
    assert (results[0].text, results[0].cached) == ("KO:New", False)


def test_without_keep_original_raises():
    with pytest.raises(AppError) as exc:
        run(
            translate_with_cache(
                Down(), TranslationCache(10), ["New"], "en", "ko", "general", policy(5)
            )
        )
    assert exc.value.code == "PROVIDER_UNAVAILABLE"


def test_keep_original_does_not_hide_other_errors():
    class Broken:
        provider = "broken"
        ready = True

        async def translate(self, texts, source, target, mode, **kw):
            raise AppError(400, "INVALID_REQUEST", "bad")

    with pytest.raises(AppError) as exc:
        run(
            translate_with_cache(
                Broken(),
                TranslationCache(10),
                ["New"],
                "en",
                "ko",
                "general",
                policy(5),
                keep_original_on_failure=True,
            )
        )
    assert exc.value.status_code == 400


# --- API: 최악의 경우에도 상한 안에 응답 ---


@pytest.fixture
def slow_client():
    """번역기가 응답하지 않고, 재시도는 많이 허용한 설정. 상한만이 응답 시간을 묶는다."""
    app = create_app()
    settings = get_settings().model_copy(
        update={
            "translation_timeout_seconds": 2.0,  # 상한이 없으면 SLACK 보다 오래 걸린다
            "translation_max_retries": 5,
            "translation_retry_base_seconds": 0.01,
            "translation_deadline_seconds": 0.2,
        }
    )
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app) as client:
        client.app.state.translator = Hanging()
        yield client


def test_screen_translation_returns_within_deadline(slow_client, png_bytes):
    start = time.perf_counter()
    res = slow_client.post(
        f"{API}/screen-translations",
        files={"image": ("f.png", png_bytes, "image/png")},
        data={"frameId": "f1", "targetLanguage": "ko"},
    )
    elapsed = time.perf_counter() - start
    assert res.status_code == 200
    assert elapsed < 0.2 + SLACK
    blocks = res.json()["blocks"]
    assert blocks and all(b["error"] == "TIMEOUT" for b in blocks)
    assert all(b["translatedText"] is None for b in blocks)


def test_translations_returns_504_within_deadline(slow_client):
    start = time.perf_counter()
    res = slow_client.post(
        f"{API}/translations",
        json={
            "requestId": "r1",
            "sourceLanguage": "en",
            "targetLanguage": "ko",
            "items": [{"id": "b1", "text": "Hello"}],
        },
    )
    assert res.status_code == 504
    assert res.json()["error"]["code"] == "TIMEOUT"
    assert time.perf_counter() - start < 0.2 + SLACK


def test_stream_returns_result_within_deadline(slow_client, png_bytes):
    with slow_client.websocket_connect(f"{API}/stream") as ws:
        ws.send_json({"type": "start", "targetLanguage": "ko"})
        start = time.perf_counter()
        ws.send_json({"type": "frame", "frameId": "f1"})
        ws.send_bytes(png_bytes)
        msg = ws.receive_json()
        elapsed = time.perf_counter() - start
        ws.send_json({"type": "stop"})
    assert msg["type"] == "result"
    assert msg["frameId"] == "f1"
    assert msg["blocks"][0]["error"] == "TIMEOUT"
    assert elapsed < 0.2 + SLACK
