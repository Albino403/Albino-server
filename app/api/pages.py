"""사람이 주소창으로 여는 페이지.

- /overlay/{sessionId} (#51): OBS 브라우저 소스용 자막 화면. 이 PC 에서만
- /read/{token} (#52): 시청자용 낭독 페이지. 읽기 토큰만 있으면 다른 기기에서도
"""

import json
from functools import cache
from pathlib import Path as FilePath
from typing import Annotated

from fastapi import APIRouter, Depends, Path
from fastapi.responses import HTMLResponse

from app.api.deps import (
    SettingsDep,
    enforce_rate_limit,
    require_overlay_access,
    require_read_page,
)
from app.schemas.common import READ_TOKEN_PATTERN, SESSION_ID_PATTERN, error_responses

PAGES = FilePath(__file__).resolve().parent.parent / "pages"

router = APIRouter(tags=["subtitles"])


@cache
def _template(name: str) -> str:
    return (PAGES / name).read_text(encoding="utf-8")


def _render(name: str, api_prefix: str) -> HTMLResponse:
    html = _template(name).replace("__API_PREFIX__", json.dumps(api_prefix))
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


@router.get(
    "/overlay/{session_id}",
    summary="OBS 자막 화면 (HTML)",
    response_class=HTMLResponse,
    responses=error_responses(400, 403, 429),
    dependencies=[Depends(require_overlay_access), Depends(enforce_rate_limit)],
)
async def overlay_page(
    session_id: Annotated[str, Path(pattern=SESSION_ID_PATTERN)],
    settings: SettingsDep,
) -> HTMLResponse:
    """투명 배경 자막 페이지. 옵션은 쿼리로: size, color, pos, duration, lines, original, bg.

    세션 ID 는 페이지 스크립트가 주소에서 읽는다 (HTML 에 끼워 넣지 않는다).
    """
    return _render("overlay.html", settings.api_prefix)


@router.get(
    "/read/{token}",
    summary="시청자 낭독 페이지 (선택 기능, HTML)",
    response_class=HTMLResponse,
    responses=error_responses(400, 404),
    dependencies=[Depends(require_read_page)],
)
async def read_page(
    token: Annotated[str, Path(pattern=READ_TOKEN_PATTERN)],
    settings: SettingsDep,
) -> HTMLResponse:
    """시청자용 낭독 페이지. 새 번역문을 화면낭독기가 읽고, 버튼으로 브라우저 TTS 를 켤 수 있다.

    방송 전·재시작 뒤처럼 세션이 없어도 페이지는 열리고, 페이지가 상태를 알려 주며 다시 연결한다.
    토큰은 페이지 스크립트가 주소에서 읽는다.
    """
    return _render("read.html", settings.api_prefix)
