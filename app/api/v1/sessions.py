from fastapi import APIRouter, Response

from app.api.deps import SessionDep, SubtitleDep
from app.schemas.common import error_responses

router = APIRouter(tags=["sessions"])


@router.delete(
    "/sessions/{session_id}",
    status_code=204,
    summary="세션 끝내기",
    responses=error_responses(401, 429, 500),
)
async def delete_session(session_id: str, sessions: SessionDep, subtitles: SubtitleDep) -> Response:
    """번역을 멈출 때 부른다. 직전 프레임 기록·문장 목록과 방송 자막을 지운다.

    없는 세션이어도 204.
    부르지 않아도 10분(SESSION_TTL_SECONDS) 동안 요청이 없으면 서버가 알아서 지운다.
    """
    # NFR-07: 직전 프레임 해시·문장 목록을 지운다. 없는 세션이어도 204 를 반환한다.
    sessions.delete(session_id)
    subtitles.clear(session_id)  # 방송 자막도 지운다 (#61)
    return Response(status_code=204)
