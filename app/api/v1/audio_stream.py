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
    svc = AudioServices(settings, recognizer, translator, cache, sessions, subtitles)
    await serve_websocket(ws, AudioStreamHandler(ws, svc))
