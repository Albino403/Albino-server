"""자막 웹 주소 /overlay/{sessionId} (#51). OBS 브라우저 소스나 브라우저 창에 띄우는 자막 화면."""

import json
from functools import cache
from pathlib import Path as FilePath
from typing import Annotated

from fastapi import APIRouter, Depends, Path
from fastapi.responses import HTMLResponse

from app.api.deps import SettingsDep, enforce_rate_limit, require_overlay_access
from app.schemas.common import SESSION_ID_PATTERN, error_responses

PAGE = FilePath(__file__).resolve().parent.parent / "pages" / "overlay.html"

router = APIRouter(
    tags=["subtitles"],
    dependencies=[Depends(require_overlay_access), Depends(enforce_rate_limit)],
)


@cache
def _template() -> str:
    return PAGE.read_text(encoding="utf-8")


@router.get(
    "/overlay/{session_id}",
    response_class=HTMLResponse,
    responses=error_responses(400, 403, 429),
)
async def overlay_page(
    session_id: Annotated[str, Path(pattern=SESSION_ID_PATTERN)],
    settings: SettingsDep,
) -> HTMLResponse:
    """투명 배경 자막 페이지. 옵션은 쿼리로: size, color, pos, duration, lines, original, bg.

    세션 ID 는 페이지 스크립트가 주소에서 읽는다 (HTML 에 끼워 넣지 않는다).
    """
    html = _template().replace("__API_PREFIX__", json.dumps(settings.api_prefix))
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})
