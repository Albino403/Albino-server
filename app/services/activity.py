"""요청이 들어오는지 서버 로그로 보기 (#127).

앱과 연결해 시연하다 "갑자기 요청이 안 온다" 고 할 때, 서버 터미널만 보고
요청이 오는지·언제 끊겼는지·어느 기기에서 오는지를 알 수 있게 한다.

- 요청이 오는 동안: 주기마다 요약 한 줄 (기기별 건수, 마지막 요청)
- 요청이 끊기면 한 번, 다시 오면 한 번
- 아무도 안 쓰는 동안은 찍지 않는다 (늘 켜 두는 학교 서버 로그가 쌓이지 않게)

남기는 것은 기기 IP·시각·경로 템플릿·상태 코드뿐이다. 이미지·문장은 남기지 않고 (NFR-06),
경로는 실제 주소 대신 템플릿(/overlay/{session_id})을 써서
세션 ID·읽기 토큰이 로그에 남지 않게 한다.
"""

import asyncio
import logging
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass

logger = logging.getLogger("albino.activity")

# 기억하는 기기 수 상한. 넘으면 오래된 기기부터 잊는다 (외부에 열린 서버에서 메모리가 늘지 않게)
MAX_CLIENTS = 100


@dataclass
class _Client:
    count: int  # 마지막 요약 뒤로 온 요청 수
    last_seen: float
    last_request: str  # "POST /api/v1/screen-translations 200"


class RequestActivity:
    """기기(IP)별 최근 요청 기록. 메모리에만 둔다."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._clients: OrderedDict[str, _Client] = OrderedDict()

    def record(self, host: str, method: str, path: str, status: int) -> None:
        now = self._clock()
        client = self._clients.pop(host, None) or _Client(0, now, "")
        client.count += 1
        client.last_seen = now
        client.last_request = f"{method} {path} {status}"
        self._clients[host] = client  # 가장 최근 기기가 맨 뒤
        while len(self._clients) > MAX_CLIENTS:
            self._clients.popitem(last=False)

    def take_counts(self) -> dict[str, int]:
        """마지막으로 부른 뒤 온 기기별 요청 수 (많은 순). 부르면 0 으로 돌린다."""
        counts = {host: c.count for host, c in self._clients.items() if c.count}
        for client in self._clients.values():
            client.count = 0
        return dict(sorted(counts.items(), key=lambda kv: -kv[1]))

    def latest(self) -> tuple[str, float, str] | None:
        """가장 최근 요청 (기기, 몇 초 전, 요청 요약). 아직 없으면 None."""
        if not self._clients:
            return None
        host, client = next(reversed(self._clients.items()))
        return host, self._clock() - client.last_seen, client.last_request


class ActivityReporter:
    """주기마다 tick() 을 불러 로그 한 줄(또는 None)을 만든다."""

    def __init__(self, activity: RequestActivity, interval: float) -> None:
        self.activity = activity
        self.interval = interval
        self.active = False
        self.seen_any = False

    def tick(self) -> str | None:
        counts = self.activity.take_counts()
        latest = self.activity.latest()
        if counts and latest:
            host, ago, last = latest
            total = sum(counts.values())
            by_host = ", ".join(f"{h} ({n})" for h, n in counts.items())
            head = "requests"
            if not self.active:
                head = "requests resumed" if self.seen_any else "requests started"
            self.active = self.seen_any = True
            return (
                f"{head}: {total} in last {self.interval:g}s from {by_host}"
                f" | last {ago:.0f}s ago from {host}: {last}"
            )
        if self.active and latest:
            self.active = False
            host, ago, last = latest
            return (
                f"requests stopped: none in last {self.interval:g}s"
                f" | last {ago:.0f}s ago from {host}: {last}"
            )
        return None


async def report_activity(reporter: ActivityReporter) -> None:
    """서버가 켜져 있는 동안 interval 마다 요약을 로그로 남긴다. 끌 때 취소하면 멈춘다."""
    if reporter.interval <= 0:
        return
    while True:
        await asyncio.sleep(reporter.interval)
        if line := reporter.tick():
            logger.info(line)
