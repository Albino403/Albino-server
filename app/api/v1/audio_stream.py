from fastapi import APIRouter, WebSocket
from starlette.websockets import WebSocketState

from app.api.deps import (
    CacheDep,
    SessionDep,
    SettingsDep,
    SttDep,
    SubtitleDep,
    TranslatorDep,
)
from app.core.errors import AppError
from app.services.audio_stream import AudioServices, AudioStreamHandler

router = APIRouter(tags=["audio-stream"])


@router.websocket("/audio-stream")
async def audio_stream(
    ws: WebSocket,
    settings: SettingsDep,
    recognizer: SttDep,
    translator: TranslatorDep,
    cache: CacheDep,
    sessions: SessionDep,
    subtitles: SubtitleDep,
) -> None:
    """실시간 음성 자막 (STT-02~04). 메시지 규격은 app/services/audio_stream.py 참고."""
    await ws.accept()
    svc = AudioServices(settings, recognizer, translator, cache, sessions, subtitles)
    handler = AudioStreamHandler(ws, svc)
    try:
        ws.app.state.rate_limiter.check(ws.client.host if ws.client else "unknown")
    except AppError as exc:
        await handler.send_error(exc)
        await ws.close(code=1008)
        return
    await handler.run()
    if ws.client_state == WebSocketState.CONNECTED:
        await ws.close()
