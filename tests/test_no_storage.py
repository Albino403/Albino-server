"""이미지·오디오를 디스크·로그에 남기지 않는지 확인 (#37, NFR-06).

- 요청 처리 중 쓰기 모드로 열린 파일이 없는지: 감사 훅(audit hook)으로 모든 open 을 본다
- 큰 업로드가 디스크 임시 파일로 넘어가지 않는지 (Starlette SpooledTemporaryFile)
- 로그에 화면 문장 원문·이미지 바이트가 없는지
- 세션 저장소에는 이미지가 아니라 해시·문장만 있고, TTL 이 지나면 지워지는지
"""

import io
import logging
import math
import os
import struct
import sys
import tempfile
from dataclasses import fields, is_dataclass

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import create_app
from app.services.session import SessionStore

API = "/api/v1"
SECRET_TEXT = "Secret quest line 7391"


# ---------- 파일 쓰기 감시 ----------

_watch: dict = {"on": False, "writes": []}
_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC


def _audit(event: str, args: tuple) -> None:
    if not _watch["on"] or event != "open":
        return
    path, mode, flags = args
    if isinstance(path, int):  # 이미 열린 파일 디스크립터
        return
    writing = (isinstance(mode, str) and any(c in mode for c in "wax+")) or (
        isinstance(flags, int) and flags & _WRITE_FLAGS
    )
    if writing and "__pycache__" not in str(path):
        _watch["writes"].append(str(path))


# 감사 훅은 지울 수 없어 모듈에서 한 번만 등록하고 플래그로 켠다
sys.addaudithook(_audit)


@pytest.fixture
def no_writes():
    _watch["writes"] = []
    _watch["on"] = True
    yield _watch["writes"]
    _watch["on"] = False


@pytest.fixture
def rollovers(monkeypatch):
    """SpooledTemporaryFile 이 디스크로 넘어간 횟수."""
    seen: list[int] = []
    original = tempfile.SpooledTemporaryFile.rollover

    def spy(self):
        seen.append(1)
        return original(self)

    monkeypatch.setattr(tempfile.SpooledTemporaryFile, "rollover", spy)
    return seen


@pytest.fixture
def client():
    with TestClient(create_app()) as c:
        yield c


def png(width: int, height: int, noise: bool = False) -> bytes:
    if noise:  # 압축이 안 돼 파일이 커진다 (실제 스크린샷 크기 흉내)
        img = Image.frombytes("RGB", (width, height), os.urandom(width * height * 3))
    else:
        img = Image.new("RGB", (width, height), "white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def post_image(client, path, data, **form):
    return client.post(
        f"{API}{path}",
        files={"image": ("frame.png", data, "image/png")},
        data={"frameId": "f1", **form},
    )


# ---------- 디스크 ----------


def test_large_upload_stays_in_memory(client, rollovers, no_writes):
    data = png(1100, 800, noise=True)
    assert 1_500_000 < len(data) < 5 * 1024 * 1024  # Starlette 기본 한도(1MB)보다 큼
    res = post_image(client, "/ocr", data)
    assert res.status_code == 200
    assert rollovers == []
    assert no_writes == []


def test_oversized_body_rejected_before_reading(client, rollovers):
    data = b"\x89PNG\r\n\x1a\n" + b"\x00" * (8 * 1024 * 1024)
    res = post_image(client, "/ocr", data)
    assert res.status_code == 413
    assert res.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"
    assert rollovers == []


def test_no_file_written_during_requests(client, no_writes):
    image = png(1280, 720)
    assert post_image(client, "/ocr", image, sessionId="s1").status_code == 200
    assert (
        post_image(client, "/screen-translations", image, targetLanguage="ko", sessionId="s1")
    ).status_code == 200
    res = client.post(
        f"{API}/translations",
        json={
            "requestId": "r1",
            "sourceLanguage": "en",
            "targetLanguage": "ko",
            "items": [{"id": "a", "text": SECRET_TEXT}],
        },
    )
    assert res.status_code == 200
    with client.websocket_connect(f"{API}/stream") as ws:
        ws.send_json({"type": "start", "targetLanguage": "ko"})
        ws.send_json({"type": "frame", "frameId": "w1"})
        ws.send_bytes(image)
        assert ws.receive_json()["type"] == "result"
    assert client.delete(f"{API}/sessions/s1").status_code == 204
    assert no_writes == []


def test_no_file_written_during_audio_stream(client, no_writes):
    tone = b"".join(
        struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / 16000))) for i in range(8000)
    )
    with client.websocket_connect(f"{API}/audio-stream") as ws:
        ws.send_json({"type": "start", "targetLanguage": "ko"})
        ws.send_bytes(tone + b"\x00\x00" * 16000)
        while ws.receive_json()["type"] != "final":
            pass
    assert no_writes == []


# ---------- 로그 ----------


def test_logs_have_no_screen_text_or_image_bytes(client, caplog):
    caplog.set_level(logging.DEBUG)
    image = png(1280, 720)
    post_image(client, "/screen-translations", image, targetLanguage="ko", sessionId="s1")
    post_image(client, "/screen-translations", image, targetLanguage="ko", sessionId="s1")
    client.post(
        f"{API}/translations",
        json={
            "requestId": "r1",
            "sourceLanguage": "en",
            "targetLanguage": "ko",
            "items": [{"id": "a", "text": SECRET_TEXT}],
        },
    )
    text = caplog.text
    assert caplog.records, "처리 로그(개수·시간)는 남아야 한다"
    assert "Welcome, adventurer!" not in text  # mock OCR 이 읽은 화면 문장
    assert "환영합니다" not in text  # 번역 결과
    assert SECRET_TEXT not in text
    assert "PNG" not in text and "\\x89" not in text


# ---------- 세션 저장소 ----------


def _contains_bytes(value, depth: int = 0) -> bool:
    if depth > 6:
        return False
    if isinstance(value, bytes | bytearray | memoryview):
        return True
    if isinstance(value, dict):
        return any(_contains_bytes(v, depth + 1) for v in value.values())
    if isinstance(value, list | tuple | set):
        return any(_contains_bytes(v, depth + 1) for v in value)
    if is_dataclass(value):
        return any(_contains_bytes(getattr(value, f.name), depth + 1) for f in fields(value))
    if hasattr(value, "model_dump"):
        return _contains_bytes(value.model_dump(), depth + 1)
    return False


def test_session_keeps_hash_and_text_not_image(client):
    post_image(client, "/screen-translations", png(1280, 720), targetLanguage="ko", sessionId="s9")
    state = client.app.state.session_store.get("s9")
    assert state is not None
    assert isinstance(state.frame_hash, str) and len(state.frame_hash) <= 64
    assert state.texts == {"Welcome, adventurer!"}
    assert not _contains_bytes(state)


def test_session_is_deleted_after_ttl():
    now = [0.0]
    store = SessionStore(600, clock=lambda: now[0])
    store.update("s", "hash", 1280, 720, [])
    assert store.get("s") is not None
    now[0] = 601
    assert store.get("s") is None
    assert len(store) == 0
