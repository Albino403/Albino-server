"""Prometheus 메트릭 /metrics (#79)."""

import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.main import create_app
from app.services.metrics import Metrics
from app.services.translation.service import TranslatedText

LOCAL = ("127.0.0.1", 50000)


def image() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (320, 180), "white").save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
def metrics_app(monkeypatch):
    monkeypatch.setenv("ENABLE_METRICS", "true")
    get_settings.cache_clear()
    app = create_app()
    yield app
    get_settings.cache_clear()


def sample(app, name: str, labels: dict[str, str] | None = None) -> float:
    return app.state.metrics.registry.get_sample_value(name, labels or {}) or 0.0


def test_default_is_off(monkeypatch):
    monkeypatch.delenv("ENABLE_METRICS", raising=False)
    assert Settings(_env_file=None).enable_metrics is False


def test_disabled_returns_404(client):
    res = client.get("/metrics")
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "NOT_FOUND"


def test_metrics_exposed_in_prometheus_format(metrics_app):
    with TestClient(metrics_app, client=LOCAL) as c:
        c.get("/api/v1/health")
        res = c.get("/metrics")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("text/plain")
    body = res.text
    assert "albino_http_requests_total" in body
    assert 'albino_engine_ready{component="ocr",name="mock"} 1.0' in body
    assert "albino_translation_cache_entries" in body


@pytest.mark.parametrize(
    "host",
    ["127.0.0.1", "::1", "192.168.0.10", "10.0.0.5", "172.17.0.2"],  # Docker 브리지 포함
)
def test_private_network_allowed(metrics_app, host):
    with TestClient(metrics_app, client=(host, 50000)) as c:
        assert c.get("/metrics").status_code == 200


@pytest.mark.parametrize("host", ["8.8.8.8", "testclient"])
def test_public_address_forbidden(metrics_app, host):
    with TestClient(metrics_app, client=(host, 50000)) as c:
        res = c.get("/metrics")
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "FORBIDDEN"


def test_proxied_request_forbidden(metrics_app):
    # cloudflared 같은 터널은 루프백에서 온 것처럼 보이지만 바깥 요청이다
    with TestClient(metrics_app, client=LOCAL) as c:
        res = c.get("/metrics", headers={"X-Forwarded-For": "8.8.8.8"})
    assert res.status_code == 403


def test_not_in_openapi(metrics_app):
    with TestClient(metrics_app, client=LOCAL) as c:
        paths = c.get("/openapi.json").json()["paths"]
    assert "/metrics" not in paths


def test_request_counted_by_route_template(metrics_app):
    with TestClient(metrics_app, client=LOCAL) as c:
        c.get("/overlay/session-abc")
        c.get("/overlay/session-xyz")
        c.get("/no-such-page")
    labels = {"method": "GET", "route": "/overlay/{session_id}", "status": "200"}
    assert sample(metrics_app, "albino_http_requests_total", labels) == 2
    unmatched = {"method": "GET", "route": "unmatched", "status": "404"}
    assert sample(metrics_app, "albino_http_requests_total", unmatched) == 1
    body = metrics_app.state.metrics.render().decode()
    # 세션 ID 는 라벨에 남지 않는다
    assert "session-abc" not in body and "no-such-page" not in body


def test_screen_translation_recorded(metrics_app):
    data = image()
    with TestClient(metrics_app, client=LOCAL) as c:
        for frame_id in ("f1", "f2"):
            res = c.post(
                "/api/v1/screen-translations",
                files={"image": ("f.png", data, "image/png")},
                data={"frameId": frame_id, "targetLanguage": "ko", "sessionId": "s1"},
            )
            assert res.status_code == 200
    # 같은 이미지라 두 번째는 OCR 생략, 번역은 캐시
    assert sample(metrics_app, "albino_frames_total", {"skipped": "false"}) == 1
    assert sample(metrics_app, "albino_frames_total", {"skipped": "true"}) == 1
    assert sample(metrics_app, "albino_ocr_duration_seconds_count") == 1
    assert sample(metrics_app, "albino_screen_duration_seconds_count") == 2
    blocks = len(res.json()["blocks"])
    assert blocks > 0
    assert sample(metrics_app, "albino_translations_total", {"result": "translated"}) == blocks
    assert sample(metrics_app, "albino_translations_total", {"result": "cached"}) == blocks


def test_ocr_endpoint_recorded(metrics_app):
    with TestClient(metrics_app, client=LOCAL) as c:
        c.post(
            "/api/v1/ocr",
            files={"image": ("f.png", image(), "image/png")},
            data={"frameId": "f1"},
        )
    assert sample(metrics_app, "albino_frames_total", {"skipped": "false"}) == 1
    assert sample(metrics_app, "albino_ocr_duration_seconds_count") == 1


class DownTranslator:
    provider = "down"
    ready = True

    async def translate(self, texts, source, target, mode, context=None):
        raise AppError(503, "PROVIDER_UNAVAILABLE", "down")


def test_translation_errors_counted_by_code(metrics_app):
    # 화면 번역은 번역기가 장애여도 200 + 문장별 error (#64). 실패 문장을 코드별로 센다
    with TestClient(metrics_app, client=LOCAL) as c:
        c.app.state.translator = DownTranslator()
        res = c.post(
            "/api/v1/screen-translations",
            files={"image": ("f.png", image(), "image/png")},
            data={"frameId": "f1", "targetLanguage": "ko"},
        )
        body = c.get("/metrics").text
    assert res.status_code == 200
    blocks = len(res.json()["blocks"])
    assert blocks > 0
    assert sample(metrics_app, "albino_translations_total", {"result": "failed"}) == blocks
    labels = {"code": "PROVIDER_UNAVAILABLE"}
    assert sample(metrics_app, "albino_translation_errors_total", labels) == blocks
    assert 'albino_engine_ready{component="translator",name="down"} 1.0' in body


def test_websocket_gauge_returns_to_zero(metrics_app):
    labels = {"path": "/api/v1/stream"}
    with TestClient(metrics_app, client=LOCAL) as c:
        with c.websocket_connect("/api/v1/stream") as ws:
            ws.send_json({"type": "start", "targetLanguage": "ko"})
            ws.send_json({"type": "frame", "frameId": "f1"})
            ws.send_bytes(image())
            assert ws.receive_json()["type"] == "result"
            assert sample(metrics_app, "albino_websocket_connections", labels) == 1
            ws.send_json({"type": "stop"})
    assert sample(metrics_app, "albino_websocket_connections", labels) == 0
    assert sample(metrics_app, "albino_screen_duration_seconds_count") == 1


def test_observe_translations_ignores_empty():
    m = Metrics()
    m.observe_translations([], 0)
    assert m.registry.get_sample_value("albino_translate_duration_seconds_count") == 0
    m.observe_translations([TranslatedText("x", cached=False)], 120)
    assert m.registry.get_sample_value("albino_translate_duration_seconds_count") == 1


def test_apps_have_separate_registries():
    # 전역 레지스트리였다면 두 번째 앱에서 중복 등록 오류가 난다
    a, b = Metrics(), Metrics()
    a.observe_frame(False, 100)
    assert b.registry.get_sample_value("albino_frames_total", {"skipped": "false"}) is None
