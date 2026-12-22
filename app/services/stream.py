"""WS /stream 실시간 화면 번역 (TRN-03, 노션 API 명세서 /api/v1/stream).

메시지 (모두 JSON 은 "type" 으로 구분):
  클라이언트 → 서버  {"type": "start", "sessionId"?, "sourceLanguage"?, "targetLanguage", "mode"?,
                      "minConfidence"?}
                     {"type": "frame", "frameId"}  바로 다음에 이미지 바이너리 1개
                     {"type": "stop"}
  서버 → 클라이언트  {"type": "result", ...screen-translations 응답과 같은 본문}
                     {"type": "error", "frameId": ... | null, "error": {"code", "message"}}

처리 중에 새 프레임이 오면 기다리던 이전 프레임은 버리고 최신 프레임만 처리한다.
"""

import asyncio
import contextlib
import logging
import uuid
from dataclasses import dataclass

from fastapi import WebSocket, WebSocketDisconnect

from app.core.errors import AppError, error_body
from app.services.image import check_image_bytes
from app.services.screen import ScreenServices, translate_screen
from app.services.translation.service import validate_languages
from app.services.ws_message import parse_message

logger = logging.getLogger("albino.stream")

MODES = {"general", "game", "education"}


@dataclass
class StreamConfig:
    session_id: str
    source_language: str
    target_language: str
    mode: str
    min_confidence: float | None


def parse_start(msg: dict, svc: ScreenServices) -> StreamConfig:
    target = msg.get("targetLanguage")
    if not isinstance(target, str):
        raise AppError(400, "INVALID_REQUEST", "start.targetLanguage is required")
    source = msg.get("sourceLanguage", "en")
    validate_languages(svc.settings, source, target)
    mode = msg.get("mode", "general")
    if mode not in MODES:
        raise AppError(400, "INVALID_REQUEST", f"start.mode must be one of {sorted(MODES)}")
    min_conf = msg.get("minConfidence")
    if min_conf is not None and not (
        isinstance(min_conf, int | float) and not isinstance(min_conf, bool) and 0 <= min_conf <= 1
    ):
        raise AppError(400, "INVALID_REQUEST", "start.minConfidence must be 0~1")
    # sessionId 가 없으면 연결마다 하나 만들어 같은 화면 생략(OCR-05)이 동작하게 한다
    session_id = msg.get("sessionId") or f"ws-{uuid.uuid4().hex}"
    return StreamConfig(session_id, source, target, mode, min_conf)


class StreamHandler:
    def __init__(self, ws: WebSocket, svc: ScreenServices) -> None:
        self.ws = ws
        self.svc = svc
        self.config: StreamConfig | None = None
        self._awaiting_frame: str | None = None  # 헤더를 받고 바이너리를 기다리는 frameId
        self._latest: tuple[str, bytes] | None = None  # 처리를 기다리는 최신 프레임
        self._has_frame = asyncio.Event()
        self._send_lock = asyncio.Lock()
        self.dropped = 0

    async def send(self, payload: dict) -> None:
        async with self._send_lock:
            await self.ws.send_json(payload)

    async def send_error(self, exc: AppError, frame_id: str | None = None) -> None:
        await self.send({"type": "error", "frameId": frame_id, **error_body(exc.code, exc.message)})

    async def run(self) -> None:
        worker = asyncio.create_task(self._worker())
        try:
            while True:
                message = await self.ws.receive()
                if message["type"] == "websocket.disconnect":
                    break
                if message.get("bytes") is not None:
                    await self._on_binary(message["bytes"])
                elif message.get("text") is not None:
                    if await self._on_text(message["text"]) == "stop":
                        break
        except WebSocketDisconnect:
            pass
        finally:
            worker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await worker
            if self.config:
                # 연결이 끝나면 이 스트림의 세션도 정리한다 (NFR-07)
                self.svc.sessions.delete(self.config.session_id)
                # 번역이 끝났으니 방송 자막도 지운다 (#61)
                if self.svc.subtitles is not None:
                    self.svc.subtitles.clear(self.config.session_id)
            if self.dropped:
                logger.info("stream closed, dropped %d stale frames", self.dropped)

    async def _on_text(self, text: str) -> str | None:
        msg, kind = parse_message(text)
        if kind == "start":
            try:
                self.config = parse_start(msg, self.svc)
            except AppError as exc:
                await self.send_error(exc)
            return kind
        if kind == "frame":
            frame_id = msg.get("frameId")
            if self.config is None:
                await self.send_error(
                    AppError(400, "INVALID_REQUEST", "send start first"), frame_id
                )
            elif not isinstance(frame_id, str) or not frame_id:
                await self.send_error(AppError(400, "INVALID_REQUEST", "frame.frameId is required"))
            else:
                self._awaiting_frame = frame_id
            return kind
        if kind == "stop":
            return kind
        await self.send_error(
            AppError(400, "INVALID_REQUEST", "message must be JSON with type start|frame|stop")
        )
        return None

    async def _on_binary(self, data: bytes) -> None:
        frame_id, self._awaiting_frame = self._awaiting_frame, None
        if frame_id is None:
            await self.send_error(
                AppError(400, "INVALID_REQUEST", "send a frame header before the image")
            )
            return
        try:
            check_image_bytes(data, self.svc.settings.max_image_bytes)
        except AppError as exc:
            await self.send_error(exc, frame_id)
            return
        if self._latest is not None:
            self.dropped += 1  # 처리되지 못한 이전 프레임은 버린다
        self._latest = (frame_id, data)
        self._has_frame.set()

    async def _worker(self) -> None:
        while True:
            await self._has_frame.wait()
            self._has_frame.clear()
            if self._latest is None or self.config is None:
                continue
            frame_id, data = self._latest
            self._latest = None
            cfg = self.config
            try:
                result = await translate_screen(
                    self.svc,
                    data,
                    frame_id,
                    cfg.session_id,
                    cfg.source_language,
                    cfg.target_language,
                    cfg.mode,
                    cfg.min_confidence,
                )
            except AppError as exc:
                await self.send_error(exc, frame_id)
                continue
            except Exception:
                logger.exception("stream frame failed")
                await self.send_error(AppError(500, "INTERNAL_ERROR", "internal error"), frame_id)
                continue
            await self.send({"type": "result", **result.model_dump(mode="json", by_alias=True)})
