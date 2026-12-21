from fastapi import APIRouter, Response

router = APIRouter(tags=["sessions"])


@router.delete("/sessions/{session_id}", status_code=204)
async def delete_session(session_id: str) -> Response:
    # TODO(NFR-07): 세션별 직전 프레임 해시·문장 목록 저장소 구현 후 여기서 삭제
    # 없는 세션이어도 204 를 반환한다.
    return Response(status_code=204)
