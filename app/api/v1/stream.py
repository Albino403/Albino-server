from fastapi import APIRouter, WebSocket
from starlette.websockets import WebSocketState

from app.api.deps import (
    CacheDep,
    OcrDep,
    SessionDep,
    SettingsDep,
    SubtitleDep,
    TranslatorDep,
)
from app.core.errors import AppError
from app.services.screen import ScreenServices
from app.services.stream import StreamHandler

router = APIRouter(tags=["stream"])


@router.websocket("/stream")
async def stream(
    ws: WebSocket,
    settings: SettingsDep,
    engine: OcrDep,
    translator: TranslatorDep,
    cache: CacheDep,
    sessions: SessionDep,
    subtitles: SubtitleDep,
) -> None:
    """실시간 화면 번역 (TRN-03). 메시지 규격은 app/services/stream.py 참고."""
    await ws.accept()
    svc = ScreenServices(settings, engine, translator, cache, sessions, subtitles)
    handler = StreamHandler(ws, svc)
    # 요청 제한은 연결 단위로 센다. 프레임은 최신 것만 처리하므로 몰려도 쌓이지 않는다
    try:
        ws.app.state.rate_limiter.check(ws.client.host if ws.client else "unknown")
    except AppError as exc:
        await handler.send_error(exc)
        await ws.close(code=1008)
        return
    await handler.run()
    if ws.client_state == WebSocketState.CONNECTED:
        await ws.close()
