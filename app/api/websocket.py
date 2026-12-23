"""WebSocket 라우트 공용 흐름 (/stream, /audio-stream)."""

from typing import Protocol

from fastapi import WebSocket
from starlette.websockets import WebSocketState

from app.api.deps import check_app_token, client_key
from app.core.config import get_settings
from app.core.errors import AppError


class Handler(Protocol):
    async def send_error(self, exc: AppError) -> None: ...

    async def run(self) -> None: ...


async def serve_websocket(ws: WebSocket, handler: Handler) -> None:
    """연결을 받고, 요청 제한을 연결 단위로 센 뒤 handler 를 돌리고 닫는다 (ERR-04).

    제한에 걸리거나 접속 토큰(#91)이 틀리면 오류 메시지를 보내고 1008(정책 위반)로 닫는다.
    """
    await ws.accept()
    try:
        ws.app.state.rate_limiter.check(client_key(ws))
        check_app_token(ws, get_settings())  # 접속 토큰 (#91)
    except AppError as exc:
        await handler.send_error(exc)
        await ws.close(code=1008)
        return
    # 열린 연결 수 (#79). 경로 템플릿이라 값이 늘지 않는다 (/api/v1/stream 등)
    gauge = ws.app.state.metrics.websockets.labels(ws.scope.get("path", "unknown"))
    gauge.inc()
    try:
        await handler.run()
    finally:
        gauge.dec()
    if ws.client_state == WebSocketState.CONNECTED:
        await ws.close()
