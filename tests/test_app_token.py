"""앱 접속 토큰 APP_TOKEN (#91).

conftest 는 APP_TOKEN 을 비워 두므로 여기서는 환경 변수로 토큰을 넣은 앱을 만든다.
테스트용 값이라 실제 키가 아니다.
"""

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.config import Settings, get_settings
from app.main import create_app

TOKEN = "test-token-for-unit-tests"
GOOD = {"X-App-Token": TOKEN}


@pytest.fixture
def token_client(monkeypatch):
    monkeypatch.setenv("APP_TOKEN", TOKEN)
    get_settings.cache_clear()
    with TestClient(create_app()) as c:
        yield c
    get_settings.cache_clear()


def _translate(client, headers=None):
    return client.post(
        "/api/v1/translations",
        json={
            "requestId": "r1",
            "sourceLanguage": "en",
            "targetLanguage": "ko",
            "items": [{"id": "1", "text": "Start"}],
        },
        headers=headers or {},
    )


def test_default_is_empty(monkeypatch):
    monkeypatch.delenv("APP_TOKEN", raising=False)
    assert Settings(_env_file=None).app_token.get_secret_value() == ""


def test_no_token_configured_allows_requests(client):
    assert _translate(client).status_code == 200


@pytest.mark.parametrize("headers", [None, {"X-App-Token": "wrong"}, {"X-App-Token": ""}])
def test_missing_or_wrong_token_is_401(token_client, headers):
    res = _translate(token_client, headers)
    assert res.status_code == 401
    body = res.json()
    assert body["error"]["code"] == "UNAUTHORIZED"
    assert TOKEN not in res.text  # 토큰 값을 응답에 넣지 않는다


def test_correct_token_passes(token_client):
    assert _translate(token_client, GOOD).status_code == 200


def test_screen_translation_and_session_need_token(token_client, png_bytes):
    files = {"image": ("f.png", png_bytes, "image/png")}
    data = {"frameId": "f1", "targetLanguage": "ko"}
    assert (
        token_client.post("/api/v1/screen-translations", files=files, data=data).status_code == 401
    )
    ok = token_client.post("/api/v1/screen-translations", files=files, data=data, headers=GOOD)
    assert ok.status_code == 200
    assert token_client.delete("/api/v1/sessions/s1").status_code == 401
    assert token_client.delete("/api/v1/sessions/s1", headers=GOOD).status_code == 204


def test_health_does_not_need_token(token_client):
    assert token_client.get("/api/v1/health").status_code == 200


def test_wrong_token_still_counts_for_rate_limit(token_client):
    token_client.app.state.rate_limiter.limit = 2
    assert _translate(token_client).status_code == 401
    assert _translate(token_client).status_code == 401
    # 토큰 추측도 요청 제한에 걸린다
    assert _translate(token_client, GOOD).status_code == 429


def test_websocket_without_token_is_closed(token_client):
    with token_client.websocket_connect("/api/v1/stream") as ws:
        msg = ws.receive_json()
        assert msg["error"]["code"] == "UNAUTHORIZED"
        with pytest.raises(WebSocketDisconnect) as exc:
            ws.receive_json()
    assert exc.value.code == 1008


def test_websocket_with_token_is_accepted(token_client, png_bytes):
    with token_client.websocket_connect("/api/v1/stream", headers=GOOD) as ws:
        ws.send_json({"type": "start", "targetLanguage": "ko"})
        ws.send_json({"type": "frame", "frameId": "f1"})
        ws.send_bytes(png_bytes)
        assert ws.receive_json()["type"] == "result"
