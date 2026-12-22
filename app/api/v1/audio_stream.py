from fastapi import APIRouter, WebSocket

from app.api.deps import (
    CacheDep,
    SessionDep,
    SettingsDep,
    SttDep,
    SubtitleDep,
    TranslatorDep,
)
from app.api.websocket import serve_websocket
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
    """실시간 음성 자막 (STT-02~04). 메시지 규격은 app/services/audio_stream.py 참고.

    범위 밖 선택 기능이라 ENABLE_AUDIO_STREAM=true 일 때만 동작한다 (#66).
    꺼져 있으면 오류 메시지(NOT_FOUND)를 보내고 1008 로 닫는다.
    """
    svc = AudioServices(settings, recognizer, translator, cache, sessions, subtitles)
    handler = AudioStreamHandler(ws, svc)
    if not settings.enable_audio_stream:
        await ws.accept()
        await handler.send_error(
            AppError(404, "NOT_FOUND", "audio stream is disabled (set ENABLE_AUDIO_STREAM=true)")
        )
        await ws.close(code=1008)
        return
    await serve_websocket(ws, handler)
