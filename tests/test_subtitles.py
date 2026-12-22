"""자막 웹 주소 (#51): 자막 모음, SSE 이벤트, /overlay 페이지, 이 PC 제한, 발행."""

import io
import json
import re
import time

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.api.deps import is_local
from app.core.config import Settings, get_settings
from app.main import create_app
from app.services.rate_limit import RateLimiter
from app.services.subtitles import QUEUE_SIZE, SubtitleHub, sse_message, subtitle_events
from tests.audio import START, receive_until_final, send_audio, silence, tone
from tests.sse import read_sse

LOCAL = ("127.0.0.1", 50000)
REMOTE = ("192.168.0.20", 50000)


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


# --- 자막 모음 ---


def test_publish_keeps_recent_history():
    hub = SubtitleHub(history=2)
    for i in range(3):
        hub.publish("s", "screen", f"t{i}", f"번역{i}")
    assert [s.text for s in hub.recent("s")] == ["t1", "t2"]
    assert hub.recent("other") == []


def test_sessions_are_separate():
    hub = SubtitleHub()
    with hub.listen("a") as qa, hub.listen("b") as qb:
        hub.publish("a", "speech", "hi", "안녕")
        assert qa.get_nowait().translated == "안녕"
        assert qb.empty()


def test_listen_cleans_up():
    hub = SubtitleHub()
    with hub.listen("s"):
        assert hub.listeners("s") == 1
    assert hub.listeners("s") == 0


def test_slow_listener_drops_oldest():
    hub = SubtitleHub()
    with hub.listen("s") as queue:
        for i in range(QUEUE_SIZE + 5):
            hub.publish("s", "screen", f"t{i}", None)
        assert queue.qsize() == QUEUE_SIZE
        assert queue.get_nowait().text == "t5"


def test_idle_sessions_expire_but_not_while_listening():
    clock = Clock()
    hub = SubtitleHub(ttl_seconds=10, clock=clock)
    hub.publish("old", "screen", "a", "가")
    with hub.listen("watched"):
        clock.now = 11
        hub.publish("new", "screen", "b", "나")  # 정리는 다음 접근 때 일어난다
        assert hub.recent("old") == []
        assert len(hub) == 2  # watched 는 보는 페이지가 있어 남는다


def test_sse_message_format():
    hub = SubtitleHub()
    subtitle = hub.publish("s", "speech", "Hello", "안녕하세요")
    message = sse_message(subtitle)
    assert message.startswith(f"event: subtitle\nid: {subtitle.id}\ndata: ")
    assert message.endswith("\n\n")
    data = json.loads(message.split("data: ", 1)[1])
    assert data == {
        "id": subtitle.id,
        "kind": "speech",
        "text": "Hello",
        "translated": "안녕하세요",
    }
    assert "안녕하세요" in message  # 한글을 \\u 로 바꾸지 않는다


@pytest.mark.anyio
async def test_subtitle_events_stream_only_new_and_ping():
    hub = SubtitleHub()
    hub.publish("s", "screen", "before", "이전")  # 연결 전 자막은 보내지 않는다
    events = subtitle_events(hub, "s", keepalive=0.05)
    assert await anext(events) == ": connected\n\n"
    assert hub.listeners("s") == 1
    assert await anext(events) == ": ping\n\n"
    hub.publish("s", "screen", "after", "이후")
    assert '"text": "after"' in await anext(events)
    await events.aclose()
    assert hub.listeners("s") == 0


# --- 이 PC 제한 ---


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("127.0.0.1", True),
        ("127.0.0.2", True),
        ("::1", True),
        ("::ffff:127.0.0.1", True),
        ("localhost", True),
        ("192.168.0.20", False),
        ("10.0.0.1", False),
        ("testclient", False),
        (None, False),
    ],
)
def test_is_local(host, expected):
    assert is_local(host) is expected


def make_client(client_addr=LOCAL, **settings) -> TestClient:
    app = create_app()
    if settings:
        app.dependency_overrides[get_settings] = lambda: Settings(mock_mode=True, **settings)
    return TestClient(app, client=client_addr)


def test_overlay_page_on_this_pc():
    with make_client() as c:
        r = c.get("/overlay/demo-1")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    assert r.headers["cache-control"] == "no-store"
    html = r.text
    assert 'const API_PREFIX = "/api/v1";' in html
    assert '<html lang="ko">' in html


def test_overlay_page_is_self_contained_and_safe():
    with make_client() as c:
        html = c.get("/overlay/demo-1").text
    # 외부 스크립트·폰트·스타일을 불러오지 않는다 (인터넷 없는 시연장에서도 동작)
    assert not re.search(r"""(src|href)\s*=\s*["']?https?:""", html)
    assert "@import" not in html
    # 자막 글자는 HTML 로 해석하지 않는다
    assert "textContent" in html
    assert "innerHTML" not in html
    # 세션 ID 를 HTML 에 끼워 넣지 않는다 (스크립트가 주소에서 읽는다)
    assert "demo-1" not in html


@pytest.mark.parametrize("path", ["/overlay/demo-1", "/api/v1/subtitles/demo-1/events"])
def test_other_pc_is_forbidden_by_default(path):
    with make_client(REMOTE) as c:
        r = c.get(path)
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "FORBIDDEN"


@pytest.mark.parametrize("header", ["x-forwarded-for", "cf-connecting-ip", "forwarded"])
def test_proxied_request_is_not_local(header):
    # 터널(cloudflared)은 이 PC 에서 서버로 연결하므로, 프록시 헤더가 있으면 다른 PC 로 본다
    with make_client() as c:
        r = c.get("/overlay/demo-1", headers={header: "203.0.113.5"})
    assert r.status_code == 403


def test_other_pc_allowed_with_setting():
    with make_client(REMOTE, overlay_allow_remote=True) as c:
        assert c.get("/overlay/demo-1").status_code == 200


@pytest.mark.parametrize("session_id", ["a%20b", "a%3Cb", "x" * 129])
def test_invalid_session_id(session_id):
    with make_client() as c:
        r = c.get(f"/overlay/{session_id}")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "INVALID_REQUEST"


@pytest.mark.anyio
async def test_events_endpoint_streams_published_subtitle():
    """실제 라우트를 ASGI 로 직접 불러 SSE 본문을 읽고, 연결을 끊으면 구독이 정리되는지 본다."""
    app = create_app()
    hub = SubtitleHub()
    app.state.subtitle_hub = hub
    app.state.rate_limiter = RateLimiter(0)  # 제한 없음
    status, headers, body = await read_sse(
        app,
        "/api/v1/subtitles/demo-1/events",
        LOCAL,
        ready=lambda: hub.listeners("demo-1") > 0,
        action=lambda: hub.publish("demo-1", "speech", "Run!", "뛰어!"),
        until=b"event: subtitle",
    )
    assert status == 200
    assert headers[b"content-type"].startswith(b"text/event-stream")
    assert headers[b"cache-control"] == b"no-cache"
    assert body.startswith(": connected\n\n")
    assert '"translated": "뛰어!"' in body
    assert hub.listeners("demo-1") == 0


# --- 발행: 화면 번역 ---


def post_frame(c: TestClient, png: bytes, frame_id: str, session_id: str | None = "s1"):
    data = {"frameId": frame_id, "targetLanguage": "ko"}
    if session_id:
        data["sessionId"] = session_id
    files = {"image": ("f.png", png, "image/png")}
    return c.post("/api/v1/screen-translations", files=files, data=data)


def test_screen_publishes_new_sentences_once(client, png_bytes):
    hub: SubtitleHub = client.app.state.subtitle_hub
    assert post_frame(client, png_bytes, "f1").status_code == 200
    assert [(s.kind, s.text, s.translated) for s in hub.recent("s1")] == [
        ("screen", "Welcome, adventurer!", "환영합니다, 모험가님!")
    ]
    # 같은 화면(skipped)은 다시 보내지 않는다
    assert post_frame(client, png_bytes, "f2").json()["skipped"] is True
    assert len(hub.recent("s1")) == 1


def test_screen_without_session_publishes_nothing(client, png_bytes):
    assert post_frame(client, png_bytes, "f1", session_id=None).status_code == 200
    assert len(client.app.state.subtitle_hub) == 0


def test_screen_translation_failure_is_not_published(client, png_bytes):
    class Failing:
        provider = "failing"
        ready = True

        async def translate(self, texts, source, target, mode, **kwargs):
            from app.services.translation.base import TranslationContentError

            raise TranslationContentError("bad")

    client.app.state.translator = Failing()
    r = post_frame(client, png_bytes, "f1")
    assert r.status_code == 200
    assert r.json()["blocks"][0]["translatedText"] is None
    assert client.app.state.subtitle_hub.recent("s1") == []


# --- 발행: 음성 자막 ---


def test_speech_final_is_published(client):
    with client.websocket_connect("/api/v1/audio-stream") as ws:
        ws.send_json({**START, "sessionId": "s1"})
        send_audio(ws, silence(200) + tone(1500) + silence(800))
        receive_until_final(ws)
    [subtitle] = client.app.state.subtitle_hub.recent("s1")
    assert (subtitle.kind, subtitle.text, subtitle.translated) == (
        "speech",
        "Welcome, adventurer!",
        "환영합니다, 모험가님!",
    )


def test_speech_without_session_publishes_nothing(client):
    with client.websocket_connect("/api/v1/audio-stream") as ws:
        ws.send_json(START)
        send_audio(ws, silence(200) + tone(1500) + silence(800))
        receive_until_final(ws)
    assert len(client.app.state.subtitle_hub) == 0


# --- 번역 종료 시 자막 지우기 (#61) ---


def test_clear_empties_recent_and_signals_listeners():
    hub = SubtitleHub()
    hub.publish("s", "screen", "a", "가")
    with hub.listen("s") as queue:
        hub.clear("s")
        assert queue.get_nowait() is None  # 지우기 신호
    assert hub.recent("s") == []


def test_clear_unknown_session_does_nothing():
    hub = SubtitleHub()
    hub.clear("nobody")
    assert len(hub) == 0  # 세션을 새로 만들지 않는다


@pytest.mark.anyio
async def test_subtitle_events_sends_clear():
    hub = SubtitleHub()
    events = subtitle_events(hub, "s")
    await anext(events)  # : connected
    hub.clear("s")
    assert await anext(events) == "event: clear\ndata: {}\n\n"
    await events.aclose()


def start_stream(ws, session_id: str = "s1") -> None:
    ws.send_json({"type": "start", "targetLanguage": "ko", "sessionId": session_id})
    ws.send_json({"type": "frame", "frameId": "f1"})
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), "white").save(buf, format="PNG")
    ws.send_bytes(buf.getvalue())
    ws.receive_json()


@pytest.mark.parametrize("how", ["stop", "disconnect"])
def test_stream_end_clears_subtitles(client, how):
    hub: SubtitleHub = client.app.state.subtitle_hub
    with client.websocket_connect("/api/v1/stream") as ws:
        start_stream(ws)
        assert len(hub.recent("s1")) == 1
        if how == "stop":
            ws.send_json({"type": "stop"})
    # 연결이 끝난 뒤 서버 쪽 정리가 끝날 때까지 잠깐 기다린다
    for _ in range(100):
        if not hub.recent("s1"):
            break
        time.sleep(0.01)
    assert hub.recent("s1") == []


def test_delete_session_clears_subtitles(client, png_bytes):
    hub: SubtitleHub = client.app.state.subtitle_hub
    assert post_frame(client, png_bytes, "f1").status_code == 200
    assert len(hub.recent("s1")) == 1
    assert client.delete("/api/v1/sessions/s1").status_code == 204
    assert hub.recent("s1") == []


@pytest.mark.parametrize("path", ["/overlay/demo-1", f"/read/{'A' * 22}"])
def test_pages_handle_clear_event(path):
    with make_client() as c:
        html = c.get(path).text
    assert 'addEventListener("clear"' in html
