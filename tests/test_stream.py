"""WS /api/v1/stream (#11, TRN-03)."""

import io
import time

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import create_app
from app.services.image import check_image_bytes
from app.services.ocr.base import OcrLine
from app.services.rate_limit import RateLimiter

URL = "/api/v1/stream"


def image(color: str = "white", fmt: str = "PNG") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), color).save(buf, format=fmt)
    return buf.getvalue()


class SlowOcr:
    name = "slow"
    ready = True

    def __init__(self) -> None:
        self.calls = 0

    def recognize(self, img):
        self.calls += 1
        time.sleep(0.3)
        return [OcrLine(text="Hello", confidence=0.9, bbox=(0, 0, 10, 10))]


@pytest.fixture
def client():
    with TestClient(create_app()) as c:
        yield c


def send_frame(ws, frame_id: str, data: bytes) -> None:
    ws.send_json({"type": "frame", "frameId": frame_id})
    ws.send_bytes(data)


def test_result_matches_screen_translations_body(client):
    with client.websocket_connect(URL) as ws:
        ws.send_json({"type": "start", "targetLanguage": "ko", "sessionId": "s1"})
        send_frame(ws, "f1", image())
        result = ws.receive_json()

    rest = client.post(
        "/api/v1/screen-translations",
        files={"image": ("f.png", image(), "image/png")},
        data={"frameId": "f1", "targetLanguage": "ko"},
    ).json()
    assert result.pop("type") == "result"
    assert set(result) == set(rest)
    assert result["frameId"] == "f1"
    assert result["blocks"][0]["translatedText"] == "환영합니다, 모험가님!"


def test_same_frame_is_skipped_within_stream(client):
    with client.websocket_connect(URL) as ws:
        ws.send_json({"type": "start", "targetLanguage": "ko"})  # sessionId 없이도
        send_frame(ws, "f1", image())
        first = ws.receive_json()
        send_frame(ws, "f2", image())
        second = ws.receive_json()
    assert first["skipped"] is False
    assert second["skipped"] is True
    assert second["blocks"][0]["cached"] is True


def test_jpeg_frame(client):
    with client.websocket_connect(URL) as ws:
        ws.send_json({"type": "start", "targetLanguage": "ko"})
        send_frame(ws, "f1", image(fmt="JPEG"))
        assert ws.receive_json()["type"] == "result"


def test_stale_frames_are_dropped(client):
    ocr = SlowOcr()
    client.app.state.ocr_engine = ocr
    with client.websocket_connect(URL) as ws:
        ws.send_json({"type": "start", "targetLanguage": "ko"})
        # f1 처리 중에 f2, f3 이 오면 f2 는 버리고 f3 만 처리한다
        send_frame(ws, "f1", image("white"))
        send_frame(ws, "f2", image("black"))
        send_frame(ws, "f3", image("red"))
        frames = [ws.receive_json()["frameId"], ws.receive_json()["frameId"]]
    assert frames == ["f1", "f3"]
    assert ocr.calls == 2


def test_stop_deletes_session(client):
    with client.websocket_connect(URL) as ws:
        ws.send_json({"type": "start", "targetLanguage": "ko", "sessionId": "keep"})
        send_frame(ws, "f1", image())
        ws.receive_json()
        assert client.app.state.session_store.get("keep") is not None
        ws.send_json({"type": "stop"})
    assert client.app.state.session_store.get("keep") is None


@pytest.mark.parametrize(
    ("start", "code"),
    [
        ({"type": "start"}, "INVALID_REQUEST"),
        ({"type": "start", "targetLanguage": "ja"}, "UNSUPPORTED_LANGUAGE"),
        ({"type": "start", "targetLanguage": "ko", "mode": "poem"}, "INVALID_REQUEST"),
        ({"type": "start", "targetLanguage": "ko", "minConfidence": 2}, "INVALID_REQUEST"),
    ],
)
def test_invalid_start(client, start, code):
    with client.websocket_connect(URL) as ws:
        ws.send_json(start)
        msg = ws.receive_json()
    assert msg == {
        "type": "error",
        "frameId": None,
        "error": {"code": code, "message": msg["error"]["message"]},
    }


def test_protocol_errors(client):
    with client.websocket_connect(URL) as ws:
        ws.send_json({"type": "frame", "frameId": "f0"})
        assert ws.receive_json()["error"]["message"] == "send start first"

        ws.send_text("not json")
        assert ws.receive_json()["error"]["code"] == "INVALID_REQUEST"

        ws.send_json({"type": "start", "targetLanguage": "ko"})
        ws.send_bytes(image())  # 헤더 없이 바이너리
        assert ws.receive_json()["error"]["code"] == "INVALID_REQUEST"

        send_frame(ws, "f1", b"GIF89a....")
        err = ws.receive_json()
        assert (err["frameId"], err["error"]["code"]) == ("f1", "UNSUPPORTED_MEDIA_TYPE")

        send_frame(ws, "f2", b"\x89PNG\r\n\x1a\nbroken")
        err = ws.receive_json()
        assert (err["frameId"], err["error"]["code"]) == ("f2", "IMAGE_DECODE_FAILED")

        # 오류 뒤에도 연결은 계속 쓸 수 있다
        send_frame(ws, "f3", image())
        assert ws.receive_json()["type"] == "result"


def test_rate_limited_connection(client):
    client.app.state.rate_limiter = RateLimiter(1)
    with client.websocket_connect(URL) as ws:
        ws.send_json({"type": "stop"})
    with client.websocket_connect(URL) as ws:
        assert ws.receive_json()["error"]["code"] == "RATE_LIMITED"


def test_check_image_bytes_size_and_type():
    from app.core.errors import AppError

    with pytest.raises(AppError) as exc:
        check_image_bytes(image(), max_bytes=10)
    assert exc.value.status_code == 413
    with pytest.raises(AppError) as exc:
        check_image_bytes(b"hello", max_bytes=100)
    assert exc.value.status_code == 415
