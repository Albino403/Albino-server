"""번역 세션 저장소 (서버 메모리).

sessionId 별로 직전 프레임 해시와 직전 OCR 문장을 기억해서
- 같은 프레임이면 OCR 을 건너뛰고 (OCR-05), 다르면 바뀐 영역만 다시 읽고 (#111, 축소 흑백 이미지)
- 직전에 없던 문장만 changed 로 표시한다 (OCR-04).
- 세션 안에서 나온 고유명사 번역을 기억해 같은 번역을 유지한다 (TRN-07).
마지막 요청 후 ttl 이 지나면 지운다 (NFR-07). 번역 캐시는 세션과 무관하게 유지된다.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from threading import Lock

from app.schemas.ocr import OcrBlock
from app.services.ocr.partial import Thumbnail

# 세션당 기억할 고유명사 수 상한 (메모리·프롬프트 길이 제한)
MAX_TERMS = 200


@dataclass
class SessionState:
    frame_hash: str | None = None
    image_width: int = 0
    image_height: int = 0
    blocks: list[OcrBlock] = field(default_factory=list)
    last_seen: float = 0.0
    # 원문 고유명사 → 번역 (처음 정해진 번역을 유지한다)
    terms: dict[str, str] = field(default_factory=dict)
    # 직전 프레임의 축소 흑백 이미지. 바뀐 영역만 OCR 할 때 비교한다 (#111). 메모리에만 둔다
    thumbnail: Thumbnail | None = None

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
                terms=dict(state.terms),
                thumbnail=state.thumbnail,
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
        thumbnail: Thumbnail | None = None,
    ) -> None:
        with self._lock:
            now = self._clock()
            self._purge_expired(now)
            previous = self._sessions.get(session_id)
            self._sessions[session_id] = SessionState(
                frame_hash=frame_hash,
                image_width=image_width,
                image_height=image_height,
                blocks=list(blocks),
                last_seen=now,
                terms=previous.terms if previous else {},
                thumbnail=thumbnail,
            )

    def get_terms(self, session_id: str) -> dict[str, str]:
        """세션의 고유명사 번역 복사본. 없으면 빈 dict."""
        state = self.get(session_id)
        return state.terms if state else {}

    def add_terms(self, session_id: str, terms: dict[str, str]) -> None:
        """새 고유명사만 추가한다. 이미 있는 번역은 바꾸지 않는다 (일관성, TRN-07)."""
        with self._lock:
            now = self._clock()
            self._purge_expired(now)
            state = self._sessions.setdefault(session_id, SessionState())
            state.last_seen = now
            for source, target in terms.items():
                if len(state.terms) >= MAX_TERMS:
                    break
                source, target = source.strip(), target.strip()
                if source and target:
                    state.terms.setdefault(source, target)

    def delete(self, session_id: str) -> None:
        with self._lock:
            self._sessions.pop(session_id, None)

    def __len__(self) -> int:
        with self._lock:
            self._purge_expired(self._clock())
            return len(self._sessions)


class SessionTerms:
    """번역 서비스(TermMemory)가 세션 고유명사를 읽고 쓰게 하는 연결."""

    def __init__(self, store: SessionStore, session_id: str) -> None:
        self._store = store
        self._session_id = session_id

    def get(self) -> dict[str, str]:
        return self._store.get_terms(self._session_id)

    def add(self, terms: dict[str, str]) -> None:
        if terms:
            self._store.add_terms(self._session_id, terms)
