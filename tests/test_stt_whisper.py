"""Whisper 어댑터를 가짜 모델로 확인 (#15). 실제 모델은 내려받지 않는다."""

import pytest

np = pytest.importorskip("numpy")

from types import SimpleNamespace  # noqa: E402

from app.services.stt.whisper import WhisperRecognizer  # noqa: E402


class FakeModel:
    def __init__(self) -> None:
        self.calls = []

    def transcribe(self, audio, **kwargs):
        self.calls.append((audio, kwargs))
        return iter([SimpleNamespace(text=" Hello "), SimpleNamespace(text="world. ")]), None


def test_converts_pcm_and_joins_segments():
    model = FakeModel()
    r = WhisperRecognizer("base.en", model=model)
    pcm = np.array([0, 16384, -32768], dtype="<i2").tobytes()
    assert r.transcribe(pcm, 16000, "en") == "Hello world."
    audio, kwargs = model.calls[0]
    assert audio.dtype == np.float32
    assert audio.tolist() == [0.0, 0.5, -1.0]
    assert kwargs["language"] is None  # 영어 전용 모델
    assert kwargs["vad_filter"] is False


def test_multilingual_model_gets_language():
    model = FakeModel()
    WhisperRecognizer("small", model=model).transcribe(b"\x01\x00", 16000, "ja")
    assert model.calls[0][1]["language"] == "ja"


def test_empty_and_wrong_rate():
    model = FakeModel()
    r = WhisperRecognizer(model=model)
    assert r.transcribe(b"", 16000, "en") == ""
    assert model.calls == []
    with pytest.raises(ValueError):
        r.transcribe(b"\x01\x00", 44100, "en")
