"""자막 웹 주소용 실시간 자막 이벤트 (#51). 화면은 app/api/overlay.py 의 /overlay/{sessionId}."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path
from fastapi.responses import StreamingResponse

from app.api.deps import SubtitleDep, require_overlay_access
from app.schemas.common import SESSION_ID_PATTERN, error_responses
from app.services.subtitles import subtitle_events

router = APIRouter(tags=["subtitles"], dependencies=[Depends(require_overlay_access)])


@router.get(
    "/subtitles/{session_id}/events",
    response_class=StreamingResponse,
    responses={
        200: {
            "content": {"text/event-stream": {}},
            "description": (
                "Server-Sent Events. `event: subtitle`, "
                '`data: {"id", "kind": "screen"|"speech", "text", "translated"}`. '
                "연결한 뒤의 새 자막만 보낸다. 15초마다 `: ping` 주석 줄."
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
