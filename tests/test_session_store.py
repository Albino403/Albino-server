from app.schemas.common import BBox
from app.schemas.ocr import OcrBlock
from app.services.session import SessionStore


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def block(text: str) -> OcrBlock:
    return OcrBlock(id="b1", text=text, confidence=0.9, bbox=BBox(x=0, y=0, width=10, height=10))


def test_update_and_get():
    store = SessionStore(ttl_seconds=600, clock=FakeClock())
    store.update("s1", "hash-a", 1280, 720, [block("Hello")])
    state = store.get("s1")
    assert state.frame_hash == "hash-a"
    assert (state.image_width, state.image_height) == (1280, 720)
    assert state.texts == {"Hello"}


def test_unknown_session_is_none():
    assert SessionStore(ttl_seconds=600).get("nope") is None


def test_get_returns_copy():
    store = SessionStore(ttl_seconds=600, clock=FakeClock())
    store.update("s1", "h", 1, 1, [block("A")])
    store.get("s1").blocks.append(block("B"))
    assert store.get("s1").texts == {"A"}


def test_expires_after_ttl_since_last_request():
    clock = FakeClock()
    store = SessionStore(ttl_seconds=600, clock=clock)
    store.update("s1", "h", 1, 1, [])
    clock.now += 599
    assert store.get("s1") is not None
    clock.now += 2
    assert store.get("s1") is None
    assert len(store) == 0


def test_touch_extends_session():
    clock = FakeClock()
    store = SessionStore(ttl_seconds=600, clock=clock)
    store.update("s1", "h", 1, 1, [block("A")])
    clock.now += 500
    store.touch("s1")
    clock.now += 500
    state = store.get("s1")
    assert state is not None and state.frame_hash == "h"


def test_expired_sessions_are_purged_on_other_access():
    clock = FakeClock()
    store = SessionStore(ttl_seconds=600, clock=clock)
    store.update("old", "h", 1, 1, [])
    clock.now += 601
    store.update("new", "h", 1, 1, [])
    assert len(store) == 1


def test_delete_unknown_session_is_noop():
    store = SessionStore(ttl_seconds=600)
    store.delete("nope")
    store.update("s1", "h", 1, 1, [])
    store.delete("s1")
    assert store.get("s1") is None
