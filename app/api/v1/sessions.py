from fastapi import APIRouter, Response

from app.api.deps import SessionDep
from app.schemas.common import error_responses

router = APIRouter(tags=["sessions"])


@router.delete("/sessions/{session_id}", status_code=204, responses=error_responses(429, 500))
async def delete_session(session_id: str, sessions: SessionDep) -> Response:
    # NFR-07: 직전 프레임 해시·문장 목록을 지운다. 없는 세션이어도 204 를 반환한다.
    sessions.delete(session_id)
    return Response(status_code=204)
