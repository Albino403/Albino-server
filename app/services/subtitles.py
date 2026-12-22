"""자막 웹 주소용 자막 모음 (#51).

세션별로 새 자막을 모아 열려 있는 자막 페이지에 실시간으로 보낸다.

- 화면 번역: 새로 나타난 문장(changed)의 번역만 (같은 메뉴가 계속 보여도 반복하지 않게)
- 음성 자막: 확정된 문장(final)
번역이 끝나면(화면 스트림 종료, 세션 삭제) clear 로 페이지의 자막을 지운다 (#61).
시청자용 낭독 페이지(#52)는 sessionId 대신 읽기 전용 토큰으로 같은 자막을 받는다.
메모리에만 두고, 보는 페이지가 없고 오래 쓰지 않은 세션은 지운다. 이미지·오디오는 받지 않는다.
"""

import asyncio
import base64
import contextlib
import hashlib
import hmac
import itertools
import json
import secrets
import time
from collections import deque
from collections.abc import AsyncIterator, Callable, Iterator
from dataclasses import asdict, dataclass, field
from typing import Literal

Kind = Literal["screen", "speech"]

# 페이지 하나가 받지 못하고 쌓인 자막이 이만큼 넘으면 오래된 것부터 버린다
QUEUE_SIZE = 50
# 자막이 없어도 이 간격으로 주석 줄을 보내 연결이 끊기지 않게 한다
KEEPALIVE_SECONDS = 15.0


@dataclass(frozen=True)
class Subtitle:
    id: int
    kind: Kind
    text: str  # 원문
    translated: str | None  # 번역 (번역하지 못했으면 None → 페이지는 원문을 보여 준다)

    def to_json(self) -> dict:
        return asdict(self)


# 페이지 큐에 넣는 "자막 지우기" 신호
CLEAR = None
Event = Subtitle | None  # None 이면 지우기


@dataclass
class _Channel:
    recent: deque[Subtitle]
    listeners: set[asyncio.Queue[Event]] = field(default_factory=set)
    last_seen: float = 0.0


class SubtitleHub:
    def __init__(
        self,
        history: int = 20,
        ttl_seconds: float = 600,
        clock: Callable[[], float] = time.monotonic,
        secret: bytes | None = None,
    ) -> None:
        self._history = history
        self._ttl = ttl_seconds
        self._clock = clock
        self._channels: dict[str, _Channel] = {}
        self._ids = itertools.count(1)
        # 읽기 토큰용 비밀값. 메모리에만 두므로 서버를 다시 시작하면 토큰(낭독 주소)이 바뀐다
        self._secret = secret if secret is not None else secrets.token_bytes(32)
        self._tokens: dict[str, str] = {}  # 읽기 토큰 → sessionId

    def read_token(self, session_id: str) -> str:
        """시청자에게 줄 읽기 전용 토큰 (#52). 토큰으로 sessionId 를 알아낼 수 없다."""
        digest = hmac.new(self._secret, session_id.encode(), hashlib.sha256).digest()
        return base64.urlsafe_b64encode(digest[:16]).decode().rstrip("=")

    def session_for_token(self, token: str) -> str | None:
        """토큰의 sessionId. 지금 자막 모음에 없는 세션(또는 틀린 토큰)이면 None."""
        session_id = self._tokens.get(token)
        if session_id is None or session_id not in self._channels:
            return None
        return session_id

    def _channel(self, session_id: str) -> _Channel:
        now = self._clock()
        self._purge(now)
        channel = self._channels.get(session_id)
        if channel is None:
            channel = self._channels[session_id] = _Channel(deque(maxlen=self._history))
            self._tokens[self.read_token(session_id)] = session_id
        channel.last_seen = now
        return channel

    def _purge(self, now: float) -> None:
        idle = [
            sid
            for sid, ch in self._channels.items()
            if not ch.listeners and now - ch.last_seen > self._ttl
        ]
        for sid in idle:
            del self._channels[sid]
            self._tokens.pop(self.read_token(sid), None)

    def publish(self, session_id: str, kind: Kind, text: str, translated: str | None) -> Subtitle:
        subtitle = Subtitle(next(self._ids), kind, text, translated)
        channel = self._channel(session_id)
        channel.recent.append(subtitle)
        self._send(channel, subtitle)
        return subtitle

    def clear(self, session_id: str) -> None:
        """번역이 끝났을 때: 최근 자막을 비우고 보는 페이지에 지우기 신호를 보낸다 (#61).

        없는 세션이면 아무것도 하지 않는다 (세션을 새로 만들지 않는다).
        """
        channel = self._channels.get(session_id)
        if channel is None:
            return
        channel.recent.clear()
        self._send(channel, CLEAR)

    @staticmethod
    def _send(channel: _Channel, event: Event) -> None:
        for queue in channel.listeners:
            if queue.full():  # 느린 페이지는 오래된 것을 버린다
                queue.get_nowait()
            queue.put_nowait(event)

    def open(self, session_id: str) -> None:
        """자막이 나오기 전에 세션을 만들어 둔다 (낭독 주소를 먼저 알려 줄 때)."""
        self._channel(session_id)

    def recent(self, session_id: str) -> list[Subtitle]:
        channel = self._channels.get(session_id)
        return list(channel.recent) if channel else []

    @contextlib.contextmanager
    def listen(self, session_id: str) -> Iterator[asyncio.Queue[Event]]:
        """자막 페이지 하나의 구독. with 블록을 벗어나면 구독을 끝낸다. None 은 지우기 신호."""
        queue: asyncio.Queue[Event] = asyncio.Queue(maxsize=QUEUE_SIZE)
        channel = self._channel(session_id)
        channel.listeners.add(queue)
        try:
            yield queue
        finally:
            channel.listeners.discard(queue)
            channel.last_seen = self._clock()

    def listeners(self, session_id: str) -> int:
        channel = self._channels.get(session_id)
        return len(channel.listeners) if channel else 0

    def __len__(self) -> int:
        return len(self._channels)


def sse_message(subtitle: Subtitle) -> str:
    data = json.dumps(subtitle.to_json(), ensure_ascii=False)
    return f"event: subtitle\nid: {subtitle.id}\ndata: {data}\n\n"


SSE_CLEAR = "event: clear\ndata: {}\n\n"


def sse_history(subtitles: list[Subtitle]) -> str:
    data = json.dumps([s.to_json() for s in subtitles], ensure_ascii=False)
    return f"event: history\ndata: {data}\n\n"


async def subtitle_events(
    hub: SubtitleHub,
    session_id: str,
    keepalive: float = KEEPALIVE_SECONDS,
    history: bool = False,
) -> AsyncIterator[str]:
    """Server-Sent Events 본문. 연결한 뒤에 나온 새 자막을 보낸다.

    history=True 면 먼저 최근 자막 목록을 `event: history` 로 한 번 보낸다 (낭독 페이지용).
    구독을 시작한 뒤에 목록을 읽으므로 그 사이에 나온 자막이 빠지거나 두 번 오지 않는다.
    페이지가 연결을 끊으면 StreamingResponse 가 이 생성기를 취소하고, with 블록이 구독을 정리한다.
    """
    with hub.listen(session_id) as queue:
        if history:
            yield sse_history(hub.recent(session_id))
        else:
            yield ": connected\n\n"  # 헤더를 바로 보내 페이지가 연결됐음을 알게 한다
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), keepalive)
            except TimeoutError:
                yield ": ping\n\n"
                continue
            yield SSE_CLEAR if event is CLEAR else sse_message(event)
