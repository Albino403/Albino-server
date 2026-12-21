import pytest

from app.core.errors import AppError
from app.services.rate_limit import RateLimiter


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_allows_up_to_limit_then_rejects():
    clock = FakeClock()
    limiter = RateLimiter(3, clock=clock)
    for _ in range(3):
        limiter.check("a")

    with pytest.raises(AppError) as exc:
        limiter.check("a")
    assert exc.value.status_code == 429
    assert exc.value.code == "RATE_LIMITED"
    assert exc.value.headers == {"Retry-After": "60"}


def test_window_slides():
    clock = FakeClock()
    limiter = RateLimiter(2, clock=clock)
    limiter.check("a")
    clock.now += 30
    limiter.check("a")

    clock.now += 20  # 첫 요청 후 50초: 아직 2개
    with pytest.raises(AppError) as exc:
        limiter.check("a")
    assert exc.value.headers == {"Retry-After": "10"}

    clock.now += 10  # 첫 요청 후 60초: 첫 요청이 빠짐
    limiter.check("a")


def test_clients_are_counted_separately():
    limiter = RateLimiter(1, clock=FakeClock())
    limiter.check("a")
    limiter.check("b")
    with pytest.raises(AppError):
        limiter.check("a")


def test_zero_limit_disables():
    limiter = RateLimiter(0, clock=FakeClock())
    for _ in range(1000):
        limiter.check("a")
    assert len(limiter) == 0


def test_idle_clients_are_purged():
    clock = FakeClock()
    limiter = RateLimiter(5, clock=clock)
    limiter.check("a")
    limiter.check("b")
    clock.now += 61
    limiter.check("c")
    assert len(limiter) == 1
