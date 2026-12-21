"""오디오 테스트 도우미: 16kHz mono 16-bit PCM 을 만들고 /audio-stream 으로 보낸다."""

import math
import struct

RATE = 16000
# /audio-stream 시작 메시지
START = {"type": "start", "targetLanguage": "ko", "sampleRate": RATE, "channels": 1}


def silence(ms: int) -> bytes:
    return b"\x00\x00" * (RATE * ms // 1000)


def tone(ms: int, amp: int = 8000) -> bytes:
    """440Hz 사인파. mock 음성 인식은 소리가 있으면 말로 본다."""
    n = RATE * ms // 1000
    return b"".join(
        struct.pack("<h", int(amp * math.sin(2 * math.pi * 440 * i / RATE))) for i in range(n)
    )


def send_audio(ws, audio: bytes, chunk_ms: int = 200) -> None:
    step = RATE * 2 * chunk_ms // 1000
    for i in range(0, len(audio), step):
        ws.send_bytes(audio[i : i + step])


def receive_until_final(ws) -> tuple[list[dict], dict]:
    """final 이 올 때까지 받는다. 반환: (그 전 메시지들, final)."""
    others = []
    while True:
        msg = ws.receive_json()
        if msg["type"] == "final":
            return others, msg
        others.append(msg)
