"""클라이언트별 요청 제한 (ERR-04). 서버 메모리에서 최근 1분 요청 시각을 센다."""

import math
import time
from collections import deque
from collections.abc import Callable
from threading import Lock

from app.core.errors import AppError

WINDOW_SECONDS = 60.0


class RateLimiter:
    """슬라이딩 윈도: 최근 60초 안의 요청이 limit 개 이상이면 거절한다. limit 0 은 제한 없음."""

    def __init__(self, limit_per_minute: int, clock: Callable[[], float] = time.monotonic) -> None:
        self.limit = limit_per_minute
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}
        self._lock = Lock()

    def check(self, key: str) -> None:
        """허용되면 요청을 기록하고, 넘으면 429 RATE_LIMITED 를 던진다."""
        if self.limit <= 0:
            return
        now = self._clock()
        with self._lock:
            self._purge(now)
            hits = self._hits.setdefault(key, deque())
            if len(hits) >= self.limit:
                retry_after = max(1, math.ceil(hits[0] + WINDOW_SECONDS - now))
                raise AppError(
                    429,
                    "RATE_LIMITED",
                    f"too many requests, retry after {retry_after}s",
                    headers={"Retry-After": str(retry_after)},
                )
            hits.append(now)

    def _purge(self, now: float) -> None:
        # 오래된 기록을 지우고, 빈 클라이언트는 메모리에서 뺀다
        cutoff = now - WINDOW_SECONDS
        for key in list(self._hits):
            hits = self._hits[key]
            while hits and hits[0] <= cutoff:
                hits.popleft()
            if not hits:
                del self._hits[key]

    def __len__(self) -> int:
        return len(self._hits)
