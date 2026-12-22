"""범위 밖 선택 기능(음성 자막·낭독 페이지)의 켜고 끄기 (#66).

conftest 가 기존 테스트를 위해 두 기능을 켜 두므로, 여기서는 환경 변수를 false 로 바꾼 앱을 만든다.
"""

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.config import Settings, get_settings
from app.main import create_app
from app.services.stt import DISABLED, create_speech_recognizer
from tests.audio import START

READ_TOKEN = "a" * 22


@pytest.fixture
def disabled_client(monkeypatch):
    monkeypatch.setenv("ENABLE_AUDIO_STREAM", "false")
    monkeypatch.setenv("ENABLE_READ_PAGE", "false")
    get_settings.cache_clear()
    # 자막·낭독 주소 발급은 이 PC 에서만 열리므로 루프백 주소로 접속한다
    with TestClient(create_app(), client=("127.0.0.1", 50000)) as c:
        yield c
    get_settings.cache_clear()


def test_defaults_are_off(monkeypatch):
    monkeypatch.delenv("ENABLE_AUDIO_STREAM", raising=False)
    monkeypatch.delenv("ENABLE_READ_PAGE", raising=False)
    settings = Settings(_env_file=None)
    assert settings.enable_audio_stream is False
    assert settings.enable_read_page is False


@pytest.mark.parametrize("mock_mode", [True, False])
def test_disabled_audio_stream_does_not_create_recognizer(mock_mode):
    recognizer = create_speech_recognizer(
        Settings(_env_file=None, mock_mode=mock_mode, enable_audio_stream=False)
    )
    assert recognizer.name == DISABLED
    assert recognizer.ready is False


def test_health_shows_stt_disabled_without_changing_status(disabled_client):
    body = disabled_client.get("/api/v1/health").json()
    assert body["status"] == "ok"
    assert body["stt"] == {"ready": False, "engine": DISABLED}


def test_audio_stream_disabled_sends_error_and_closes(disabled_client):
    with disabled_client.websocket_connect("/api/v1/audio-stream") as ws:
        msg = ws.receive_json()
        assert msg["type"] == "error"
        assert msg["error"]["code"] == "NOT_FOUND"
        assert "ENABLE_AUDIO_STREAM" in msg["error"]["message"]
        with pytest.raises(WebSocketDisconnect) as closed:
            ws.send_json(START)
            ws.receive_json()
    assert closed.value.code == 1008


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/subtitles/demo/read-url",
        f"/api/v1/read/{READ_TOKEN}/events",
        f"/read/{READ_TOKEN}",
    ],
)
def test_read_page_disabled_is_404(disabled_client, path):
    res = disabled_client.get(path)
    assert res.status_code == 404
    assert res.json()["error"]["code"] == "NOT_FOUND"
    assert "ENABLE_READ_PAGE" in res.json()["error"]["message"]


def test_overlay_and_screen_subtitles_still_work_when_disabled(disabled_client, png_bytes):
    """방송 자막 주소(#51, 확장 제안)는 선택 기능과 상관없이 켜져 있다."""
    assert disabled_client.get("/overlay/demo").status_code == 200
    res = disabled_client.post(
        "/api/v1/screen-translations",
        files={"image": ("frame.png", png_bytes, "image/png")},
        data={"frameId": "f-1", "targetLanguage": "ko", "sessionId": "demo"},
    )
    assert res.status_code == 200
