"""PCM 조각을 문장(세그먼트) 단위로 나눈다 (STT-02, 03).

Whisper 는 스트리밍 엔진이 아니라서, 서버가 소리를 모아 두고
- 말하는 중에는 partial_interval 마다 지금까지 모인 소리로 "인식 중" 결과(partial)를 내고
- 말 뒤에 silence 만큼 조용하거나 max_segment 를 넘으면 문장을 확정(final)한다.

말·무음은 30ms 프레임의 소리 크기(RMS)로 가른다. 외부 VAD 라이브러리를 쓰지 않는다.
말의 시작·끝은 소리가 작아 문턱 아래로 잘리기 쉬워서, 인식기에는 앞 PRE_ROLL_MS·뒤 TAIL_MS 를
붙여 넘긴다 (붙이지 않으면 Whisper 가 첫·끝 단어를 놓쳤다, docs/stt-poc.md). 시각은 말 구간 기준.
"""

import math
import struct
from collections import deque
from dataclasses import dataclass

FRAME_MS = 30
BYTES_PER_SAMPLE = 2  # 16-bit PCM
PRE_ROLL_MS = 150
TAIL_MS = 300


@dataclass
class Partial:
    segment_id: int
    pcm: bytes


@dataclass
class Final:
    segment_id: int
    pcm: bytes
    start_ms: int
    end_ms: int


def rms(frame: bytes) -> float:
    """16-bit PCM 프레임의 소리 크기 (0~32768)."""
    n = len(frame) // BYTES_PER_SAMPLE
    if n == 0:
        return 0.0
    samples = struct.unpack(f"<{n}h", frame[: n * BYTES_PER_SAMPLE])
    return math.sqrt(sum(s * s for s in samples) / n)


class Segmenter:
    def __init__(
        self,
        sample_rate: int = 16000,
        silence_ms: int = 600,
        max_segment_ms: int = 10000,
        partial_interval_ms: int = 1000,
        energy_threshold: float = 500.0,
    ) -> None:
        self.sample_rate = sample_rate
        self.frame_bytes = sample_rate * FRAME_MS // 1000 * BYTES_PER_SAMPLE
        self.silence_frames = max(1, silence_ms // FRAME_MS)
        self.max_frames = max(1, max_segment_ms // FRAME_MS)
        self.partial_frames = max(1, partial_interval_ms // FRAME_MS)
        self.threshold = energy_threshold

        self._pending = b""  # 아직 프레임 하나가 안 된 나머지
        self._recent: deque[bytes] = deque(maxlen=PRE_ROLL_MS // FRAME_MS)  # 말 시작 전 프레임
        self._pre_roll = b""
        self.tail_frames = TAIL_MS // FRAME_MS
        self._speech = bytearray()  # 지금 문장의 소리 (말 시작부터)
        self._in_speech = False
        self._silent_run = 0
        self._since_partial = 0
        self._frames_total = 0  # 스트림 시작부터 받은 프레임 수 (시각 계산용)
        self._segment_start = 0
        self._next_id = 1

    def _ms(self, frames: int) -> int:
        return frames * FRAME_MS

    def feed(self, chunk: bytes) -> list[Partial | Final]:
        """PCM 조각을 넣고, 그 사이에 생긴 partial·final 을 순서대로 돌려준다."""
        events: list[Partial | Final] = []
        data = self._pending + chunk
        cut = len(data) - len(data) % self.frame_bytes
        self._pending = data[cut:]
        for i in range(0, cut, self.frame_bytes):
            events.extend(self._frame(data[i : i + self.frame_bytes]))
        return events

    def _frame(self, frame: bytes) -> list[Partial | Final]:
        self._frames_total += 1
        loud = rms(frame) >= self.threshold
        if not self._in_speech:
            if not loud:
                self._recent.append(frame)
                return []
            # 스트림 맨 앞이라 앞 소리가 모자라면 무음으로 채운다 (Whisper 가 첫 단어를 놓치지 않게)
            missing = self._recent.maxlen - len(self._recent)
            self._pre_roll = bytes(missing * self.frame_bytes) + b"".join(self._recent)
            self._recent.clear()
            self._in_speech = True
            self._segment_start = self._frames_total - 1
            self._speech = bytearray()
            self._silent_run = 0
            self._since_partial = 0

        self._speech += frame
        self._silent_run = 0 if loud else self._silent_run + 1
        self._since_partial += 1
        frames = len(self._speech) // self.frame_bytes

        if self._silent_run >= self.silence_frames or frames >= self.max_frames:
            return [self._finish()]
        if self._since_partial >= self.partial_frames:
            self._since_partial = 0
            return [Partial(self._next_id, self._pre_roll + bytes(self._speech))]
        return []

    def _finish(self) -> Final:
        # 끝의 무음은 TAIL_MS 만 남기고 잘라서 인식기에 넘긴다
        speech_frames = len(self._speech) // self.frame_bytes - self._silent_run
        keep = speech_frames + min(self._silent_run, self.tail_frames)
        pcm = self._pre_roll + bytes(self._speech[: keep * self.frame_bytes])
        final = Final(
            self._next_id,
            pcm,
            self._ms(self._segment_start),
            self._ms(self._segment_start + speech_frames),
        )
        self._next_id += 1
        self._in_speech = False
        self._speech = bytearray()
        self._silent_run = 0
        return final

    def flush(self) -> list[Final]:
        """stop 때 남은 말을 확정한다."""
        if not self._in_speech:
            return []
        self._silent_run = 0
        return [self._finish()]
