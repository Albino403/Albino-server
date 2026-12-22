from fastapi import APIRouter, Depends

from app.api.deps import enforce_rate_limit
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
api_router.include_router(ocr.router, dependencies=limited)
api_router.include_router(translations.router, dependencies=limited)
api_router.include_router(screen_translations.router, dependencies=limited)
api_router.include_router(sessions.router, dependencies=limited)
api_router.include_router(subtitles.router, dependencies=limited)
# 낭독 페이지는 같은 와이파이 시청자들이 IP 를 공유할 수 있어 접속 수로만 제한한다 (#52)
api_router.include_router(read.router)
# WebSocket 은 연결할 때 라우트 안에서 요청 제한을 센다
api_router.include_router(stream.router)
api_router.include_router(audio_stream.router)
