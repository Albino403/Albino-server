from fastapi import APIRouter, Depends

from app.api.deps import enforce_rate_limit, require_app_token
from app.api.v1 import (
    audio_stream,
    health,
    ocr,
    read,
    screen_translations,
    sessions,
    stream,
    subtitles,
    translations,
)

api_router = APIRouter()
# 상태 확인은 제한하지 않는다
api_router.include_router(health.router)

limited = [Depends(enforce_rate_limit)]
# 앱만 부르는 API 는 접속 토큰도 검사한다 (#91, APP_TOKEN 이 비면 검사 안 함). 요청 제한이 먼저
app_only = [*limited, Depends(require_app_token)]
api_router.include_router(ocr.router, dependencies=app_only)
api_router.include_router(translations.router, dependencies=app_only)
api_router.include_router(screen_translations.router, dependencies=app_only)
api_router.include_router(sessions.router, dependencies=app_only)
api_router.include_router(subtitles.router, dependencies=limited)
# 낭독 페이지는 같은 와이파이 시청자들이 IP 를 공유할 수 있어 접속 수로만 제한한다 (#52)
api_router.include_router(read.router)
# WebSocket 은 연결할 때 라우트 안에서 요청 제한을 센다
api_router.include_router(stream.router)
api_router.include_router(audio_stream.router)
