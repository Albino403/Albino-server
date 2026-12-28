"""요청 활동 로그 (#127)."""

import logging
import time

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import create_app
from app.services import activity as activity_module
from app.services.activity import ActivityReporter, RequestActivity

API = "/api/v1"


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def reporter(clock) -> ActivityReporter:
    return ActivityReporter(RequestActivity(clock=clock), interval=10)


# ---------- 기록 ----------


def test_counts_by_host_and_resets(clock):
    activity = RequestActivity(clock=clock)
    for _ in range(3):
        activity.record("192.168.0.87", "POST", "/api/v1/screen-translations", 200)
    activity.record("192.168.0.116", "GET", "/api/v1/health", 200)
    assert activity.take_counts() == {"192.168.0.87": 3, "192.168.0.116": 1}
    assert activity.take_counts() == {}


def test_latest_is_most_recent_request(clock):
    activity = RequestActivity(clock=clock)
    activity.record("192.168.0.87", "POST", "/api/v1/screen-translations", 200)
    clock.now += 5
    activity.record("192.168.0.116", "GET", "/api/v1/health", 200)
    clock.now += 2
    assert activity.latest() == ("192.168.0.116", 2.0, "GET /api/v1/health 200")


def test_forgets_oldest_hosts_beyond_limit(clock, monkeypatch):
    monkeypatch.setattr(activity_module, "MAX_CLIENTS", 2)
    activity = RequestActivity(clock=clock)
    for host in ("a", "b", "c"):
        activity.record(host, "GET", "/", 200)
    assert set(activity.take_counts()) == {"b", "c"}


# ---------- 로그 줄 ----------


def test_nothing_logged_before_any_request(reporter):
    assert reporter.tick() is None


def test_started_then_summary_then_stopped_then_resumed(reporter, clock):
    act = reporter.activity
    act.record("192.168.0.87", "POST", "/api/v1/screen-translations", 200)
    clock.now += 1
    line = reporter.tick()
    assert line.startswith("requests started: 1 in last 10s from 192.168.0.87 (1)")
    assert "last 1s ago from 192.168.0.87: POST /api/v1/screen-translations 200" in line

    act.record("192.168.0.87", "POST", "/api/v1/screen-translations", 200)
    assert reporter.tick().startswith("requests: 1 in last 10s")

    clock.now += 25
    line = reporter.tick()
    assert line.startswith("requests stopped: none in last 10s")
    assert "last 25s ago from 192.168.0.87" in line

    # 아무도 안 쓰는 동안은 찍지 않는다
    clock.now += 600
    assert reporter.tick() is None

    act.record("192.168.0.87", "POST", "/api/v1/screen-translations", 504)
    assert reporter.tick().startswith("requests resumed: 1 in last 10s")


def test_summary_lists_hosts_by_count(reporter):
    act = reporter.activity
    act.record("192.168.0.116", "GET", "/api/v1/health", 200)
    for _ in range(4):
        act.record("192.168.0.87", "POST", "/api/v1/screen-translations", 200)
    assert "5 in last 10s from 192.168.0.87 (4), 192.168.0.116 (1)" in reporter.tick()


# ---------- 서버 연결 ----------


@pytest.fixture
def activity_app(monkeypatch):
    monkeypatch.setenv("ACTIVITY_LOG_SECONDS", "0.05")
    monkeypatch.setenv("ENABLE_METRICS", "true")
    get_settings.cache_clear()
    yield create_app()
    get_settings.cache_clear()


def test_server_logs_requests_with_route_template(activity_app, caplog):
    caplog.set_level(logging.INFO, logger="albino.activity")
    with TestClient(activity_app) as client:
        client.get(f"{API}/health")
        # 세션 ID 는 로그에 남지 않고 경로 템플릿만 남는다
        client.get("/overlay/secret-session-123")
        client.get("/metrics")  # Prometheus 수집은 세지 않는다
        time.sleep(0.3)
    # 요청이 주기 경계에 걸칠 수 있어 건수는 보지 않는다 (CI 가 느릴 때)
    assert "requests started:" in caplog.text
    assert "from testclient" in caplog.text
    assert "GET /overlay/{session_id}" in caplog.text or "GET /api/v1/health" in caplog.text
    assert "secret-session-123" not in caplog.text
    assert "/metrics" not in caplog.text
    assert "requests stopped" in caplog.text


def test_disabled_when_zero(monkeypatch, caplog):
    monkeypatch.setenv("ACTIVITY_LOG_SECONDS", "0")
    get_settings.cache_clear()
    caplog.set_level(logging.INFO, logger="albino.activity")
    try:
        with TestClient(create_app()) as client:
            client.get(f"{API}/health")
            time.sleep(0.1)
    finally:
        get_settings.cache_clear()
    assert "requests" not in caplog.text


def test_api_paths_keep_prefix(activity_app, caplog):
    caplog.set_level(logging.INFO, logger="albino.activity")
    with TestClient(activity_app) as client:
        client.get(f"{API}/health")
        time.sleep(0.15)
    assert "GET /api/v1/health 200" in caplog.text
