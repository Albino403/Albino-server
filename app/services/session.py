"""번역 세션 저장소 (서버 메모리).

sessionId 별로 직전 프레임 해시와 직전 OCR 문장을 기억해서
- 같은 프레임이면 OCR 을 건너뛰고 (OCR-05)
- 직전에 없던 문장만 changed 로 표시한다 (OCR-04).
마지막 요청 후 ttl 이 지나면 지운다 (NFR-07). 번역 캐시는 세션과 무관하게 유지된다.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from threading import Lock

from app.schemas.ocr import OcrBlock


@dataclass
class SessionState:
    frame_hash: str | None = None
    image_width: int = 0
    image_height: int = 0
    blocks: list[OcrBlock] = field(default_factory=list)
    last_seen: float = 0.0

    @property
    def texts(self) -> set[str]:
        return {b.text for b in self.blocks}


class SessionStore:
    def __init__(self, ttl_seconds: float, clock: Callable[[], float] = time.monotonic) -> None:
        self._ttl = ttl_seconds
        self._clock = clock
        self._sessions: dict[str, SessionState] = {}
        self._lock = Lock()

    def _purge_expired(self, now: float) -> None:
        expired = [sid for sid, s in self._sessions.items() if now - s.last_seen > self._ttl]
        for sid in expired:
            del self._sessions[sid]

    def get(self, session_id: str) -> SessionState | None:
        """세션 상태 복사본. 없거나 만료됐으면 None. 조회해도 last_seen 은 갱신하지 않는다."""
        with self._lock:
            self._purge_expired(self._clock())
            state = self._sessions.get(session_id)
            if state is None:
                return None
            return SessionState(
                frame_hash=state.frame_hash,
                image_width=state.image_width,
                image_height=state.image_height,
                blocks=list(state.blocks),
                last_seen=state.last_seen,
            )

    def touch(self, session_id: str) -> None:
        """같은 프레임이라 OCR 을 건너뛴 요청도 활동으로 본다."""
        with self._lock:
            now = self._clock()
            self._purge_expired(now)
            self._sessions.setdefault(session_id, SessionState()).last_seen = now

    def update(
        self,
        session_id: str,
        frame_hash: str,
        image_width: int,
        image_height: int,
        blocks: list[OcrBlock],
    ) -> None:
        with self._lock:
            now = self._clock()
            self._purge_expired(now)
            self._sessions[session_id] = SessionState(
                frame_hash=frame_hash,
                image_width=image_width,
                image_height=image_height,
                blocks=list(blocks),
                last_seen=now,
            )

    def delete(self, session_id: str) -> None:
        with self._lock:
            self._sessions.pop(session_id, None)

    def __len__(self) -> int:
        with self._lock:
            self._purge_expired(self._clock())
            return len(self._sessions)
