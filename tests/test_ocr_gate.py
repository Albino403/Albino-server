"""OCR 차례 관리 (#106).

한 번에 하나만, 기다린 시간도 제한 시간에, 시간 초과 뒤 작업이 쌓이지 않게.
"""

import asyncio
import io
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.core.config import APP_CLIENT_TIMEOUT_SECONDS, Settings, get_settings
from app.main import create_app, time_budget_warning
from app.services.ocr import OcrLine
from app.services.ocr.gate import OcrGate, OcrQueueTimeout

API = "/api/v1"


class Tracker:
    """동시에 몇 개가 돌았는지, 언제 시작·끝났는지 기록한다."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.running = 0
        self.max_running = 0
        self.spans: list[tuple[float, float]] = []

    def job(self, seconds: float, result=None, error: Exception | None = None):
        def run():
            with self._lock:
                self.running += 1
                self.max_running = max(self.max_running, self.running)
            start = time.perf_counter()
            time.sleep(seconds)
            with self._lock:
                self.running -= 1
                self.spans.append((start, time.perf_counter()))
            if error:
                raise error
            return result

        return run


def run(coro):
    return asyncio.run(coro)


# ---------- OcrGate ----------


def test_runs_one_at_a_time():
    tracker = Tracker()

    async def main():
        gate = OcrGate()
        return await asyncio.gather(*(gate.run(tracker.job(0.05, i), 5) for i in range(4)))

    assert run(main()) == [0, 1, 2, 3]
    assert tracker.max_running == 1


def test_queue_timeout_does_not_start_ocr():
    tracker = Tracker()

    async def main():
        gate = OcrGate()
        first = asyncio.create_task(gate.run(tracker.job(0.3), 5))
        await asyncio.sleep(0.02)
        with pytest.raises(OcrQueueTimeout):
            await gate.run(tracker.job(0.01, "second"), 0.05)
        await first

    run(main())
    assert len(tracker.spans) == 1  # 두 번째 OCR 은 시작하지 않았다


def test_waiting_counts_toward_timeout():
    """앞 OCR 을 0.2초 기다리고 0.2초 걸리면, 제한 0.3초는 넘는다."""
    tracker = Tracker()

    async def main():
        gate = OcrGate()
        first = asyncio.create_task(gate.run(tracker.job(0.2), 5))
        await asyncio.sleep(0.01)
        start = time.perf_counter()
        with pytest.raises(TimeoutError) as info:
            await gate.run(tracker.job(0.2), 0.3)
        elapsed = time.perf_counter() - start
        await first
        return info.value, elapsed

    error, elapsed = run(main())
    assert not isinstance(error, OcrQueueTimeout)  # 차례는 받았고, 도는 중에 시간이 끝났다
    assert elapsed < 0.5  # 제한 0.3초 + 여유 (느린 CI)


def test_timed_out_ocr_keeps_the_turn_until_it_really_ends():
    """시간 초과로 응답을 먼저 돌려줘도, 돌던 OCR 이 끝나기 전에는 다음 OCR 이 시작하지 않는다."""
    tracker = Tracker()

    async def main():
        gate = OcrGate()
        with pytest.raises(TimeoutError):
            await gate.run(tracker.job(0.3), 0.05)
        assert gate.busy  # 응답은 돌아왔지만 스레드는 아직 돈다
        await gate.run(tracker.job(0.01), 5)
        assert not gate.busy

    run(main())
    (first_start, first_end), (second_start, _) = sorted(tracker.spans)
    assert second_start >= first_end
    assert tracker.max_running == 1


def test_error_is_raised_and_turn_is_released():
    tracker = Tracker()

    async def main():
        gate = OcrGate()
        with pytest.raises(ValueError):
            await gate.run(tracker.job(0.01, error=ValueError("boom")), 5)
        assert not gate.busy
        return await gate.run(tracker.job(0.01, "ok"), 5)

    assert run(main()) == "ok"


def test_cancelled_wait_releases_after_ocr_ends():
    """요청이 끊겨 기다림이 취소돼도 차례는 OCR 이 끝난 뒤 돌아온다."""
    tracker = Tracker()

    async def main():
        gate = OcrGate()
        task = asyncio.create_task(gate.run(tracker.job(0.2), 5))
        await asyncio.sleep(0.02)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert gate.busy
        await asyncio.sleep(0.3)
        assert not gate.busy

    run(main())


# ---------- 설정 ----------


def test_default_timeout_fits_app_limit():
    s = Settings(_env_file=None)
    assert s.ocr_timeout_seconds == 10
    assert s.ocr_timeout_seconds + s.translation_deadline_seconds <= APP_CLIENT_TIMEOUT_SECONDS
    assert time_budget_warning(s) is None


def test_warns_when_budget_exceeds_app_limit():
    s = Settings(_env_file=None, ocr_timeout_seconds=15)
    message = time_budget_warning(s)
    assert message and "OCR_TIMEOUT_SECONDS(15)" in message and "12s" in message


# ---------- API ----------


class SlowOcr:
    """seconds 만큼 걸리는 가짜 OCR. 동시에 몇 개 돌았는지 센다."""

    name = "slow"
    ready = True

    def __init__(self, seconds: float) -> None:
        self.tracker = Tracker()
        self.seconds = seconds

    def recognize(self, image):
        return self.tracker.job(self.seconds, [OcrLine("Hello", 0.99, (10, 10, 100, 20))])()


def png(color: str) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (320, 200), color).save(buf, format="PNG")
    return buf.getvalue()


def make_client(**settings) -> TestClient:
    app = create_app()
    if settings:
        overridden = get_settings().model_copy(update=settings)
        app.dependency_overrides[get_settings] = lambda: overridden
    return TestClient(app)


def post_ocr(client, image: bytes, session_id: str | None = None):
    data = {"frameId": "f"}
    if session_id:
        data["sessionId"] = session_id
    return client.post(f"{API}/ocr", files={"image": ("f.png", image, "image/png")}, data=data)


def test_concurrent_requests_never_run_ocr_together():
    with make_client() as client:
        engine = SlowOcr(0.05)
        client.app.state.ocr_engine = engine
        colors = ["red", "green", "blue", "yellow"]
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda c: post_ocr(client, png(c)), colors))
    assert [r.status_code for r in results] == [200] * 4
    assert engine.tracker.max_running == 1


def test_busy_ocr_returns_504_with_existing_error_format():
    """앞 OCR 이 시간 초과 뒤에도 돌고 있으면, 다음 요청은 차례를 못 받고 504 TIMEOUT."""
    with make_client(ocr_timeout_seconds=0.1) as client:
        client.app.state.ocr_engine = SlowOcr(0.6)
        first = post_ocr(client, png("red"))
        second = post_ocr(client, png("green"))
    assert first.status_code == 504
    assert second.status_code == 504
    assert second.json()["error"]["code"] == "TIMEOUT"
    assert "busy" in second.json()["error"]["message"]


def test_same_frame_does_not_wait_for_busy_ocr():
    """같은 화면(해시 일치)은 OCR 을 건너뛰므로, 다른 OCR 이 돌고 있어도 바로 응답한다."""
    with make_client() as client:
        engine = SlowOcr(0.05)
        client.app.state.ocr_engine = engine
        white = png("white")
        assert post_ocr(client, white, session_id="a").status_code == 200

        engine.seconds = 0.8
        with ThreadPoolExecutor(1) as pool:
            slow = pool.submit(post_ocr, client, png("black"), "b")
            time.sleep(0.1)  # b 의 OCR 이 차례를 잡게 둔다
            start = time.perf_counter()
            again = post_ocr(client, white, session_id="a")
            elapsed = time.perf_counter() - start
            assert slow.result().status_code == 200
    assert again.status_code == 200
    assert again.json()["skipped"] is True
    assert elapsed < 0.6  # 느린 OCR(0.8초)을 기다리지 않았다


def test_ocr_ms_excludes_waiting_but_total_includes_it():
    """ocrMs 는 OCR 자체 시간만. 차례를 기다린 시간은 totalMs 에 들어간다."""
    with make_client() as client:
        client.app.state.ocr_engine = SlowOcr(0.3)

        def screen(color):
            res = client.post(
                f"{API}/screen-translations",
                files={"image": ("f.png", png(color), "image/png")},
                data={"frameId": color, "targetLanguage": "ko"},
            )
            assert res.status_code == 200
            return res.json()["timings"]

        with ThreadPoolExecutor(2) as pool:
            timings = list(pool.map(screen, ["red", "blue"]))
    later = max(timings, key=lambda t: t["totalMs"])
    for t in timings:
        assert 250 <= t["ocrMs"] < 500  # 0.3초 OCR, 기다린 시간은 빠진다
    assert later["totalMs"] >= 550  # 앞 OCR(0.3초)을 기다린 시간 포함
