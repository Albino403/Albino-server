"""WS /api/v1/audio-stream (#15, STT-02~04)."""

import math
import struct
import threading

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.errors import AppError
from app.main import create_app
from app.services.audio_stream import MAX_CHUNK_BYTES
from app.services.rate_limit import RateLimiter

URL = "/api/v1/audio-stream"
RATE = 16000
START = {"type": "start", "targetLanguage": "ko", "sampleRate": RATE, "channels": 1}


def silence(ms: int) -> bytes:
    return b"\x00\x00" * (RATE * ms // 1000)


def tone(ms: int) -> bytes:
    n = RATE * ms // 1000
    return b"".join(
        struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / RATE))) for i in range(n)
    )


def send_audio(ws, audio: bytes, chunk_ms: int = 200) -> None:
    step = RATE * 2 * chunk_ms // 1000
    for i in range(0, len(audio), step):
        ws.send_bytes(audio[i : i + step])


def receive_until_final(ws) -> tuple[list[dict], dict]:
    others = []
    while True:
        msg = ws.receive_json()
        if msg["type"] == "final":
            return others, msg
        others.append(msg)


@pytest.fixture
def client():
    with TestClient(create_app()) as c:
        yield c


def test_partial_then_final_with_translation(client):
    with client.websocket_connect(URL) as ws:
        ws.send_json(START)
        send_audio(ws, silence(200) + tone(1500) + silence(800))
        others, final = receive_until_final(ws)
    assert all(m["type"] == "partial" for m in others)
    assert others, "1초 넘게 말하면 partial 이 와야 한다"
    assert others[0] == {"type": "partial", "segmentId": 1, "text": "Welcome, adventurer!"}
    assert final == {
        "type": "final",
        "segmentId": 1,
        "text": "Welcome, adventurer!",
        "translatedText": "환영합니다, 모험가님!",
        "startMs": 180,
        "endMs": 1710,
    }


def test_stop_flushes_remaining_speech_then_closes(client):
    with client.websocket_connect(URL) as ws:
        ws.send_json(START)
        send_audio(ws, tone(500))  # 무음 없이 끝남
        ws.send_json({"type": "stop"})
        others, final = receive_until_final(ws)
        assert final["segmentId"] == 1
        assert final["startMs"] == 0
        with pytest.raises(WebSocketDisconnect):  # 서버가 연결을 닫는다
            ws.receive_json()


def test_audio_before_start_is_error(client):
    with client.websocket_connect(URL) as ws:
        ws.send_bytes(tone(100))
        msg = ws.receive_json()
    assert msg["type"] == "error"
    assert msg["error"]["code"] == "INVALID_REQUEST"


@pytest.mark.parametrize(
    "patch",
    [
        {"sampleRate": 44100},
        {"channels": 2},
        {"targetLanguage": None},
        {"sourceLanguage": "auto"},
        {"targetLanguage": "xx"},
    ],
)
def test_invalid_start(client, patch):
    msg = {**START, **patch}
    if msg["targetLanguage"] is None:
        del msg["targetLanguage"]
    with client.websocket_connect(URL) as ws:
        ws.send_json(msg)
        err = ws.receive_json()
    assert err["type"] == "error"
    assert err["error"]["code"] in {"INVALID_REQUEST", "UNSUPPORTED_LANGUAGE"}


def test_unknown_message_and_too_large_chunk(client):
    with client.websocket_connect(URL) as ws:
        ws.send_text("not json")
        assert ws.receive_json()["error"]["code"] == "INVALID_REQUEST"
        ws.send_json(START)
        ws.send_bytes(b"\x00" * (MAX_CHUNK_BYTES + 2))
        assert ws.receive_json()["error"]["code"] == "PAYLOAD_TOO_LARGE"


def test_translation_failure_still_sends_original(client):
    class Broken:
        provider = "broken"
        ready = True

        async def translate(self, texts, source, target, mode, **kwargs):
            raise AppError(503, "PROVIDER_UNAVAILABLE", "down")

    client.app.state.translator = Broken()
    with client.websocket_connect(URL) as ws:
        ws.send_json(START)
        send_audio(ws, tone(500) + silence(800))
        others, final = receive_until_final(ws)
    assert others[-1]["type"] == "error"
    assert others[-1]["segmentId"] == 1
    assert others[-1]["error"]["code"] == "PROVIDER_UNAVAILABLE"
    assert final["text"] == "Welcome, adventurer!"
    assert final["translatedText"] is None


def test_stt_unavailable_reports_error(client):
    from app.services.stt.base import UnavailableSpeechRecognizer

    client.app.state.speech_recognizer = UnavailableSpeechRecognizer("whisper")
    with client.websocket_connect(URL) as ws:
        ws.send_json(START)
        send_audio(ws, tone(500) + silence(800))
        msg = ws.receive_json()
    assert msg["type"] == "error"
    assert msg["error"]["code"] == "STT_UNAVAILABLE"


def test_previous_finals_are_sent_as_context(client):
    seen = []

    class Recording:
        provider = "rec"
        ready = True

        async def translate(self, texts, source, target, mode, context=None, **kwargs):
            seen.append(context)
            return [f"t{len(seen)}" for _ in texts]

    class Counting:
        name = "count"
        ready = True

        def __init__(self) -> None:
            self.n = 0
            self.lock = threading.Lock()

        def transcribe(self, pcm, sample_rate, language):
            with self.lock:
                self.n += 1
                return f"line {self.n}"

    client.app.state.translator = Recording()
    client.app.state.speech_recognizer = Counting()
    with client.websocket_connect(URL) as ws:
        # partial 이 안 생기도록 말+무음이 1초보다 짧게 한다
        ws.send_json(START)
        send_audio(ws, tone(200) + silence(700))
        _, first = receive_until_final(ws)
        send_audio(ws, tone(200) + silence(700))
        _, second = receive_until_final(ws)
    assert (first["text"], second["text"]) == ("line 1", "line 2")
    assert seen[0] in (None, [])
    assert seen[1] == ["line 1"]


def test_rate_limited_connection_is_closed(client):
    client.app.state.rate_limiter = RateLimiter(1)
    with client.websocket_connect(URL) as ws:
        ws.send_json({"type": "stop"})
    with client.websocket_connect(URL) as ws:
        msg = ws.receive_json()
    assert msg["error"]["code"] == "RATE_LIMITED"
