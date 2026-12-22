"""시청자용 낭독 페이지 (#52): 읽기 토큰, 낭독 주소 발급, 낭독 이벤트, 페이지 접근성 요소."""

import json
import re

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings, get_settings
from app.main import create_app
from app.schemas.common import READ_TOKEN_PATTERN
from app.services.rate_limit import RateLimiter
from app.services.subtitles import SubtitleHub, subtitle_events
from tests.sse import read_sse

LOCAL = ("127.0.0.1", 50000)
REMOTE = ("192.168.0.20", 50000)

# --- 읽기 토큰 ---


def test_read_token_is_stable_and_url_safe():
    hub = SubtitleHub(secret=b"k" * 32)
    token = hub.read_token("session-1")
    assert token == hub.read_token("session-1")
    assert re.fullmatch(READ_TOKEN_PATTERN, token)
    assert "session-1" not in token
    assert token != hub.read_token("session-2")


def test_read_token_changes_with_secret():
    # 서버를 다시 시작하면(비밀값이 바뀌면) 주소도 바뀐다
    assert SubtitleHub().read_token("s") != SubtitleHub().read_token("s")


def test_session_for_token_only_for_live_sessions():
    now = [0.0]
    hub = SubtitleHub(ttl_seconds=10, clock=lambda: now[0])
    token = hub.read_token("s")
    assert hub.session_for_token(token) is None  # 아직 없는 세션
    hub.open("s")
    assert hub.session_for_token(token) == "s"
    assert hub.session_for_token("A" * 22) is None
    now[0] = 11
    hub.open("other")  # 정리는 다음 접근 때
    assert hub.session_for_token(token) is None


@pytest.mark.anyio
async def test_history_event_first_then_only_new():
    hub = SubtitleHub()
    hub.publish("s", "screen", "Old", "이전")
    events = subtitle_events(hub, "s", history=True)
    first = await anext(events)
    assert first.startswith("event: history\ndata: ")
    [old] = json.loads(first.split("data: ", 1)[1])
    assert old["translated"] == "이전"
    hub.publish("s", "speech", "New", "새 문장")
    assert '"translated": "새 문장"' in await anext(events)
    await events.aclose()


# --- 낭독 주소 발급 (이 PC 에서만) ---


def make_client(client_addr=LOCAL, **settings) -> TestClient:
    app = create_app()
    if settings:
        app.dependency_overrides[get_settings] = lambda: Settings(mock_mode=True, **settings)
    return TestClient(app, client=client_addr)


def test_read_url_on_this_pc():
    with make_client() as c:
        r = c.get("/api/v1/subtitles/s1/read-url")
        hub: SubtitleHub = c.app.state.subtitle_hub
    assert r.status_code == 200
    body = r.json()
    assert body["token"] == hub.read_token("s1")
    assert body["path"] == f"/read/{body['token']}"
    assert body["url"].startswith("http://") and body["url"].endswith(body["path"])
    # 자막이 나오기 전에도 시청자가 들어올 수 있게 세션을 만들어 둔다
    assert hub.session_for_token(body["token"]) == "s1"


def test_read_url_forbidden_from_other_pc():
    with make_client(REMOTE) as c:
        r = c.get("/api/v1/subtitles/s1/read-url")
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "FORBIDDEN"


# --- 낭독 이벤트 (토큰이 맞으면 다른 기기에서도) ---


def test_unknown_token_is_404_even_from_other_pc():
    with make_client(REMOTE) as c:
        r = c.get(f"/api/v1/read/{'A' * 22}/events")
    assert r.status_code == 404  # 403 이 아니다: 다른 기기 접근은 막지 않는다
    assert r.json()["error"]["code"] == "NOT_FOUND"


@pytest.mark.parametrize("token", ["short", "A" * 23, "A" * 21 + "%2B"])
def test_malformed_token_is_400(token):
    with make_client(REMOTE) as c:
        assert c.get(f"/api/v1/read/{token}/events").status_code == 400
        assert c.get(f"/read/{token}").status_code == 400


def test_too_many_viewers():
    with make_client(REMOTE, read_max_viewers=1) as c:
        hub: SubtitleHub = c.app.state.subtitle_hub
        with hub.listen("s1"):  # 이미 한 명 보는 중
            r = c.get(f"/api/v1/read/{hub.read_token('s1')}/events")
    assert r.status_code == 429
    assert r.json()["error"]["code"] == "TOO_MANY_VIEWERS"


@pytest.mark.anyio
async def test_read_events_stream_history_then_new_from_other_pc():
    app = create_app()
    hub = SubtitleHub()
    app.state.subtitle_hub = hub
    hub.publish("s1", "screen", "Old", "이전")
    status, headers, body = await read_sse(
        app,
        f"/api/v1/read/{hub.read_token('s1')}/events",
        REMOTE,
        ready=lambda: hub.listeners("s1") > 0,
        action=lambda: hub.publish("s1", "speech", "Run!", "뛰어!"),
        until=b"event: subtitle",
    )
    assert status == 200
    assert headers[b"content-type"].startswith(b"text/event-stream")
    assert body.startswith("event: history\n")
    assert body.index('"이전"') < body.index("event: subtitle")
    assert '"translated": "뛰어!"' in body
    assert hub.listeners("s1") == 0


# --- 낭독 페이지 ---


def page(client_addr=REMOTE) -> str:
    with make_client(client_addr) as c:
        r = c.get(f"/read/{'A' * 22}")
    assert r.status_code == 200  # 다른 기기에서도, 세션이 아직 없어도 열린다
    assert r.headers["content-type"].startswith("text/html")
    return r.text


def test_read_page_accessibility_basics():
    html = page()
    assert '<html lang="ko">' in html
    assert 'role="log"' in html and 'aria-live="polite"' in html  # 새 문장을 화면낭독기가 읽음
    assert 'role="status"' in html  # 연결 상태 알림
    assert 'aria-pressed="false"' in html  # 소리로 읽기 토글
    assert "<h1>" in html and "<h2" in html
    # 모든 입력에 이름표가 있다
    for input_id in re.findall(r'<(?:input|select)[^>]*id="([^"]+)"', html):
        assert f'<label for="{input_id}">' in html, input_id
    # 원문은 영어 발음으로 읽히게
    assert 'lang = "en"' in html
    assert ":focus-visible" in html


def test_read_page_is_plain_text_and_self_contained():
    html = page()
    assert "textContent" in html
    assert "innerHTML" not in html
    assert not re.search(r"""(src|href)\s*=\s*["']?https?:""", html)
    assert "A" * 22 not in html  # 토큰은 스크립트가 주소에서 읽는다
    assert 'const API_PREFIX = "/api/v1";' in html
    # 화면낭독기가 읽어 버릴 이모지·장식 문자가 없다
    assert not re.search(r"[\U0001F300-\U0001FAFF☀-➿⭐✅❌]", html)


def test_read_routes_skip_ip_rate_limit():
    # 같은 와이파이의 시청자들은 IP 가 같을 수 있다
    with make_client(REMOTE) as c:
        c.app.state.rate_limiter = RateLimiter(1)
        hub: SubtitleHub = c.app.state.subtitle_hub
        hub.open("s1")
        for _ in range(3):
            assert c.get(f"/read/{hub.read_token('s1')}").status_code == 200
