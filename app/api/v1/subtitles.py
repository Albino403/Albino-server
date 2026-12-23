"""자막 웹 주소용 실시간 자막 이벤트 (#51)와 낭독 주소 발급 (#52). 이 PC 에서만 연다.

화면은 app/api/pages.py 의 /overlay/{sessionId}, /read/{token}.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request
from fastapi.responses import StreamingResponse

from app.api.deps import SubtitleDep, require_overlay_access, require_read_page
from app.schemas.common import SESSION_ID_PATTERN, error_responses
from app.schemas.subtitles import ReadUrlResponse
from app.services.network import lan_ip
from app.services.subtitles import subtitle_events

router = APIRouter(tags=["subtitles"], dependencies=[Depends(require_overlay_access)])


@router.get(
    "/subtitles/{session_id}/events",
    summary="방송 자막 실시간 받기 (SSE)",
    response_class=StreamingResponse,
    responses={
        200: {
            "content": {"text/event-stream": {}},
            "description": (
                "Server-Sent Events. `event: subtitle`, "
                '`data: {"id", "kind": "screen"|"speech", "text", "translated"}`. '
                "연결한 뒤의 새 자막만 보낸다. 번역이 끝나면 `event: clear` (자막 지우기). "
                "15초마다 `: ping` 주석 줄."
            ),
        },
        **error_responses(400, 403, 429),
    },
)
async def subtitle_stream(
    session_id: Annotated[str, Path(pattern=SESSION_ID_PATTERN)],
    hub: SubtitleDep,
) -> StreamingResponse:
    """세션의 새 자막(화면 번역의 새 문장, 음성 자막의 확정 문장)을 실시간으로 보낸다."""
    return StreamingResponse(
        subtitle_events(hub, session_id),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get(
    "/subtitles/{session_id}/read-url",
    summary="낭독 페이지 주소 받기 (선택 기능)",
    responses=error_responses(400, 403, 404, 429),
    dependencies=[Depends(require_read_page)],
)
async def read_url(
    session_id: Annotated[str, Path(pattern=SESSION_ID_PATTERN)],
    hub: SubtitleDep,
    request: Request,
) -> ReadUrlResponse:
    """시청자용 낭독 페이지 주소 (#52). 스트리머 앱이 받아 방송 공지·채팅에 알린다.

    시청자에게 sessionId 를 주지 않도록 읽기 전용 토큰으로 된 주소를 돌려준다.
    """
    hub.open(session_id)  # 자막이 나오기 전에 시청자가 먼저 들어와도 기다릴 수 있게
    token = hub.read_token(session_id)
    path = f"/read/{token}"
    base = request.url
    host = lan_ip() or base.hostname or "localhost"
    port = f":{base.port}" if base.port else ""
    return ReadUrlResponse(token=token, path=path, url=f"{base.scheme}://{host}{port}{path}")
