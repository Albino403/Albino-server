"""음성 인식 엔진·Segmenter (#15, STT-02~04). 모델 내려받기·외부 호출 없음."""

import math
import struct
import sys

import pytest

from app.core.config import Settings
from app.core.errors import AppError
from app.services.stt import create_speech_recognizer
from app.services.stt.base import UnavailableSpeechRecognizer
from app.services.stt.mock import MockSpeechRecognizer
from app.services.stt.segmenter import Final, Partial, Segmenter, rms

RATE = 16000


def silence(ms: int) -> bytes:
    return b"\x00\x00" * (RATE * ms // 1000)


def tone(ms: int, amp: int = 8000) -> bytes:
    n = RATE * ms // 1000
    return b"".join(
        struct.pack("<h", int(amp * math.sin(2 * math.pi * 440 * i / RATE))) for i in range(n)
    )


def test_rms():
    assert rms(silence(30)) == 0
    assert rms(tone(30)) > 5000


def test_segmenter_splits_on_silence():
    seg = Segmenter(RATE, silence_ms=600, partial_interval_ms=1000)
    events = seg.feed(silence(300) + tone(1200) + silence(800) + tone(400))
    finals = [e for e in events if isinstance(e, Final)]
    partials = [e for e in events if isinstance(e, Partial)]
    assert partials and all(p.segment_id == 1 for p in partials)
    assert len(finals) == 1
    assert (finals[0].segment_id, finals[0].start_ms, finals[0].end_ms) == (1, 300, 1500)
    # 인식기에는 말 앞 150ms, 뒤 300ms 를 붙여 넘기고 나머지 무음은 자른다
    assert len(finals[0].pcm) == RATE * 2 * (150 + 1200 + 300) // 1000
    [last] = seg.flush()
    assert last.segment_id == 2
    assert last.start_ms == 2280
    assert seg.flush() == []


def test_pre_roll_is_padded_at_stream_start():
    seg = Segmenter(RATE)
    [final] = seg.feed(tone(300) + silence(700))
    assert final.start_ms == 0
    assert len(final.pcm) == RATE * 2 * (150 + 300 + 300) // 1000
    assert final.pcm[:100] == bytes(100)


def test_segmenter_accepts_odd_chunk_sizes():
    seg = Segmenter(RATE, silence_ms=300)
    audio = tone(600) + silence(400)
    events = []
    for i in range(0, len(audio), 777):  # 프레임 경계와 맞지 않는 크기
        events += seg.feed(audio[i : i + 777])
    assert [type(e) for e in events if isinstance(e, Final)] == [Final]


def test_segmenter_cuts_long_speech():
    seg = Segmenter(RATE, max_segment_ms=1000, partial_interval_ms=10000)
    finals = [e for e in seg.feed(tone(2500)) if isinstance(e, Final)]
    assert len(finals) == 2
    assert finals[0].end_ms - finals[0].start_ms == 990  # 30ms 프레임 33개


def test_silence_only_gives_nothing():
    seg = Segmenter(RATE)
    assert seg.feed(silence(3000)) == []
    assert seg.flush() == []


def test_mock_recognizer():
    m = MockSpeechRecognizer()
    assert m.transcribe(tone(100), RATE, "en") == "Welcome, adventurer!"
    assert m.transcribe(b"", RATE, "en") == ""


def test_unavailable_recognizer_raises_503():
    u = UnavailableSpeechRecognizer("whisper")
    assert u.ready is False
    with pytest.raises(AppError) as exc:
        u.transcribe(tone(100), RATE, "en")
    assert (exc.value.status_code, exc.value.code) == (503, "STT_UNAVAILABLE")


def test_factory_mock_mode():
    s = Settings(mock_mode=True, stt_engine="whisper")
    assert create_speech_recognizer(s).name == "mock"


def test_factory_unknown_engine():
    r = create_speech_recognizer(Settings(mock_mode=False, stt_engine="nope"))
    assert r.ready is False


def test_factory_whisper_not_installed(monkeypatch):
    # faster-whisper(또는 numpy)가 없는 환경과 같게 만든다
    monkeypatch.setitem(sys.modules, "app.services.stt.whisper", None)
    r = create_speech_recognizer(Settings(mock_mode=False, stt_engine="whisper"))
    assert r.ready is False and r.name == "whisper"


def test_factory_whisper_load_failure(monkeypatch):
    pytest.importorskip("numpy")
    from app.services.stt import whisper

    def boom(*args, **kwargs):
        raise RuntimeError("download failed")

    monkeypatch.setattr(whisper, "WhisperRecognizer", boom)
    r = create_speech_recognizer(Settings(mock_mode=False, stt_engine="whisper"))
    assert r.ready is False
