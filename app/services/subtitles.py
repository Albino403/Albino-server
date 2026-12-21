"""자막 웹 주소용 자막 모음 (#51).

세션별로 새 자막을 모아 열려 있는 자막 페이지에 실시간으로 보낸다.

- 화면 번역: 새로 나타난 문장(changed)의 번역만 (같은 메뉴가 계속 보여도 반복하지 않게)
- 음성 자막: 확정된 문장(final)
메모리에만 두고, 보는 페이지가 없고 오래 쓰지 않은 세션은 지운다. 이미지·오디오는 받지 않는다.
"""

import asyncio
import contextlib
import itertools
import json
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


@dataclass
class _Channel:
    recent: deque[Subtitle]
    listeners: set[asyncio.Queue[Subtitle]] = field(default_factory=set)
    last_seen: float = 0.0


class SubtitleHub:
    def __init__(
        self,
        history: int = 20,
        ttl_seconds: float = 600,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._history = history
        self._ttl = ttl_seconds
        self._clock = clock
        self._channels: dict[str, _Channel] = {}
        self._ids = itertools.count(1)

    def _channel(self, session_id: str) -> _Channel:
        now = self._clock()
        self._purge(now)
        channel = self._channels.get(session_id)
        if channel is None:
            channel = self._channels[session_id] = _Channel(deque(maxlen=self._history))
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

    def publish(self, session_id: str, kind: Kind, text: str, translated: str | None) -> Subtitle:
        subtitle = Subtitle(next(self._ids), kind, text, translated)
        channel = self._channel(session_id)
        channel.recent.append(subtitle)
        for queue in channel.listeners:
            if queue.full():  # 느린 페이지는 오래된 자막을 버린다
                queue.get_nowait()
            queue.put_nowait(subtitle)
        return subtitle

    def recent(self, session_id: str) -> list[Subtitle]:
        channel = self._channels.get(session_id)
        return list(channel.recent) if channel else []

    @contextlib.contextmanager
    def listen(self, session_id: str) -> Iterator[asyncio.Queue[Subtitle]]:
        """자막 페이지 하나의 구독. with 블록을 벗어나면 구독을 끝낸다."""
        queue: asyncio.Queue[Subtitle] = asyncio.Queue(maxsize=QUEUE_SIZE)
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


async def subtitle_events(
    hub: SubtitleHub, session_id: str, keepalive: float = KEEPALIVE_SECONDS
) -> AsyncIterator[str]:
    """Server-Sent Events 본문. 연결한 뒤에 나온 새 자막만 보낸다 (지난 자막은 다시 띄우지 않는다).

    페이지가 연결을 끊으면 StreamingResponse 가 이 생성기를 취소하고, with 블록이 구독을 정리한다.
    """
    with hub.listen(session_id) as queue:
        yield ": connected\n\n"  # 헤더를 바로 보내 페이지가 연결됐음을 알게 한다
        while True:
            try:
                subtitle = await asyncio.wait_for(queue.get(), keepalive)
            except TimeoutError:
                yield ": ping\n\n"
                continue
            yield sse_message(subtitle)
