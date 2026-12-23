"""시청자용 낭독 페이지의 실시간 자막 (#52). 화면은 app/api/pages.py 의 /read/{token}.

시청자는 다른 기기에서 열기 때문에 이 PC 제한을 두지 않는다. 대신 추측할 수 없는 읽기 토큰이
필요하고, 세션당 동시 접속 수(READ_MAX_VIEWERS)를 제한한다. 같은 와이파이의 시청자는 IP 가 같을 수
있어서 IP 당 요청 제한은 적용하지 않는다.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Path
from fastapi.responses import StreamingResponse

from app.api.deps import SettingsDep, SubtitleDep, require_read_page
from app.core.errors import AppError
from app.schemas.common import READ_TOKEN_PATTERN, error_responses
from app.services.subtitles import subtitle_events

router = APIRouter(tags=["subtitles"], dependencies=[Depends(require_read_page)])


@router.get(
    "/read/{token}/events",
    summary="낭독 페이지 자막 받기 (선택 기능, SSE)",
    response_class=StreamingResponse,
    responses={
        200: {
            "content": {"text/event-stream": {}},
            "description": (
                "Server-Sent Events. 처음에 `event: history` (최근 자막 배열) 한 번, "
                "이후 새 자막마다 `event: subtitle`, 번역이 끝나면 `event: clear`. "
                "형식은 /subtitles/{sessionId}/events 와 같다."
            ),
        },
        **error_responses(400, 404, 429),
    },
)
async def read_events(
    token: Annotated[str, Path(pattern=READ_TOKEN_PATTERN)],
    hub: SubtitleDep,
    settings: SettingsDep,
) -> StreamingResponse:
    """낭독 페이지가 받는 번역문. 지난 자막은 목록용, 새 자막은 자동 낭독용."""
    session_id = hub.session_for_token(token)
    if session_id is None:
        raise AppError(404, "NOT_FOUND", "no live session for this read address")
    if hub.listeners(session_id) >= settings.read_max_viewers:
        raise AppError(429, "TOO_MANY_VIEWERS", "too many viewers for this session")
    return StreamingResponse(
        subtitle_events(hub, session_id, history=True),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
