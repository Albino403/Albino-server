"""WS /audio-stream 실시간 음성 자막 (STT-02~04, 노션 API 명세서 /api/v1/audio-stream).

메시지 (JSON 은 "type" 으로 구분):
  클라이언트 → 서버  {"type": "start", "targetLanguage", "sourceLanguage"?, "sessionId"?,
                      "sampleRate": 16000, "channels": 1}
                     바이너리: 16-bit little-endian mono PCM 조각 (100~500ms 권장)
                     {"type": "stop"}  남은 소리를 처리한 뒤 종료
  서버 → 클라이언트  {"type": "partial", "segmentId", "text"}  인식 중인 원문 (STT-02)
                     {"type": "final", "segmentId", "text", "translatedText",
                      "startMs", "endMs"}
                     {"type": "error", "segmentId": ... | null, "error": {"code", "message"}}

startMs·endMs 는 첫 오디오부터의 시각.
오디오는 메모리에서만 다루고 저장하지 않는다 (NFR-06).
"""

import asyncio
import contextlib
import logging
from collections import deque
from dataclasses import dataclass

from fastapi import WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool

from app.core.config import Settings
from app.core.errors import AppError, error_body
from app.services.cache import TranslationCache
from app.services.session import SessionStore, SessionTerms
from app.services.stt.base import SpeechRecognizer
from app.services.stt.segmenter import Final, Partial, Segmenter
from app.services.subtitles import SubtitleHub
from app.services.translation import Translator
from app.services.translation.service import (
    AUTO,
    RetryPolicy,
    translate_with_cache,
    validate_languages,
)
from app.services.ws_message import parse_message

logger = logging.getLogger("albino.audio")

SAMPLE_RATE = 16000
# 한 메시지 최대 크기: 16kHz mono 16-bit 로 2초 (권장은 100~500ms)
MAX_CHUNK_BYTES = SAMPLE_RATE * 2 * 2
# 번역 문맥으로 넘길 직전 자막 수 (TRN-04)
CONTEXT_FINALS = 3


@dataclass
class AudioServices:
    settings: Settings
    recognizer: SpeechRecognizer
    translator: Translator
    cache: TranslationCache
    sessions: SessionStore
    subtitles: SubtitleHub | None = None  # 자막 웹 주소로 보낼 곳 (#51)


@dataclass
class AudioConfig:
    session_id: str | None
    source_language: str
    target_language: str


def parse_start(msg: dict, settings: Settings) -> AudioConfig:
    target = msg.get("targetLanguage")
    if not isinstance(target, str):
        raise AppError(400, "INVALID_REQUEST", "start.targetLanguage is required")
    source = msg.get("sourceLanguage", "en")
    if source == AUTO:
        raise AppError(400, "INVALID_REQUEST", "sourceLanguage auto is not supported for audio")
    validate_languages(settings, source, target)
    if source != "en" and settings.stt_model.endswith(".en"):
        # 영어 전용 Whisper 모델은 다른 언어를 엉뚱한 영어로 받아 적는다
        raise AppError(400, "UNSUPPORTED_LANGUAGE", f"unsupported audio language: {source}")
    if msg.get("sampleRate", SAMPLE_RATE) != SAMPLE_RATE or msg.get("channels", 1) != 1:
        raise AppError(400, "INVALID_REQUEST", "audio must be 16000 Hz mono 16-bit PCM")
    session_id = msg.get("sessionId")
    return AudioConfig(session_id if isinstance(session_id, str) else None, source, target)


class AudioStreamHandler:
    def __init__(self, ws: WebSocket, svc: AudioServices) -> None:
        self.ws = ws
        self.svc = svc
        self.config: AudioConfig | None = None
        self.segmenter: Segmenter | None = None
        self._finals: deque[Final] = deque()
        self._partial: Partial | None = None  # 처리를 기다리는 최신 partial 하나
        self._wake = asyncio.Event()
        self._stopping = False
        self._send_lock = asyncio.Lock()
        self._history: deque[str] = deque(maxlen=CONTEXT_FINALS)

    async def send(self, payload: dict) -> None:
        async with self._send_lock:
            await self.ws.send_json(payload)

    async def send_error(self, exc: AppError, segment_id: int | None = None) -> None:
        payload = {"type": "error", "segmentId": segment_id, **error_body(exc.code, exc.message)}
        await self.send(payload)

    async def run(self) -> None:
        worker = asyncio.create_task(self._worker())
        stopped = False
        try:
            while True:
                message = await self.ws.receive()
                if message["type"] == "websocket.disconnect":
                    break
                if message.get("bytes") is not None:
                    await self._on_audio(message["bytes"])
                elif message.get("text") is not None and await self._on_text(message["text"]):
                    stopped = True
                    break
        except WebSocketDisconnect:
            pass
        finally:
            if stopped:
                # stop: 남은 문장까지 처리하고 끝낸다
                await worker
            else:
                worker.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await worker

    async def _on_text(self, text: str) -> bool:
        """stop 이면 True."""
        msg, kind = parse_message(text)
        if kind == "start":
            try:
                self.config = parse_start(msg, self.svc.settings)
            except AppError as exc:
                await self.send_error(exc)
                return False
            s = self.svc.settings
            self.segmenter = Segmenter(
                SAMPLE_RATE, s.stt_silence_ms, s.stt_max_segment_ms, s.stt_partial_interval_ms
            )
            return False
        if kind == "stop":
            if self.segmenter:
                self._finals.extend(self.segmenter.flush())
            self._stopping = True
            self._wake.set()
            return True
        await self.send_error(
            AppError(400, "INVALID_REQUEST", "message must be JSON with type start|stop")
        )
        return False

    async def _on_audio(self, chunk: bytes) -> None:
        if self.segmenter is None:
            await self.send_error(AppError(400, "INVALID_REQUEST", "send start first"))
            return
        if len(chunk) > MAX_CHUNK_BYTES:
            await self.send_error(
                AppError(413, "PAYLOAD_TOO_LARGE", f"audio chunk exceeds {MAX_CHUNK_BYTES} bytes")
            )
            return
        for event in self.segmenter.feed(chunk):
            if isinstance(event, Final):
                self._finals.append(event)
                self._partial = None  # 확정된 문장의 partial 은 필요 없다
            else:
                self._partial = event  # 밀리면 이전 partial 은 버린다
        self._wake.set()

    async def _worker(self) -> None:
        while True:
            if not self._finals and self._partial is None:
                if self._stopping:
                    return
                await self._wake.wait()
                self._wake.clear()
                continue
            if self._finals:
                await self._handle_final(self._finals.popleft())
            elif self._partial is not None and not self._stopping:
                partial, self._partial = self._partial, None
                await self._handle_partial(partial)
            else:
                self._partial = None

    async def _transcribe(self, pcm: bytes, segment_id: int) -> str | None:
        assert self.config is not None
        try:
            return await run_in_threadpool(
                self.svc.recognizer.transcribe, pcm, SAMPLE_RATE, self.config.source_language
            )
        except AppError as exc:
            await self.send_error(exc, segment_id)
        except Exception:
            logger.exception("stt failed")
            await self.send_error(AppError(500, "INTERNAL_ERROR", "internal error"), segment_id)
        return None

    async def _handle_partial(self, partial: Partial) -> None:
        text = await self._transcribe(partial.pcm, partial.segment_id)
        if text:
            await self.send({"type": "partial", "segmentId": partial.segment_id, "text": text})

    async def _handle_final(self, final: Final) -> None:
        assert self.config is not None
        text = await self._transcribe(final.pcm, final.segment_id)
        if not text:
            return  # 말소리가 아니었거나 인식 실패
        translated: str | None = None
        cfg = self.config
        try:
            results, _ = await translate_with_cache(
                self.svc.translator,
                self.svc.cache,
                [text],
                cfg.source_language,
                cfg.target_language,
                "general",
                RetryPolicy.from_settings(self.svc.settings),
                list(self._history),
                SessionTerms(self.svc.sessions, cfg.session_id) if cfg.session_id else None,
            )
            translated = results[0].text
            if results[0].error:
                # 이 문장만 번역 실패 (ERR-03). 원문 자막은 그대로 보낸다
                await self.send_error(
                    AppError(503, results[0].error, "translation failed"), final.segment_id
                )
        except AppError as exc:
            # 번역이 실패해도 원문 자막은 보낸다 (앱은 원문만 표시)
            await self.send_error(exc, final.segment_id)
        self._history.append(text)
        if cfg.session_id and self.svc.subtitles is not None:
            self.svc.subtitles.publish(cfg.session_id, "speech", text, translated)
        await self.send(
            {
                "type": "final",
                "segmentId": final.segment_id,
                "text": text,
                "translatedText": translated,
                "startMs": final.start_ms,
                "endMs": final.end_ms,
            }
        )
