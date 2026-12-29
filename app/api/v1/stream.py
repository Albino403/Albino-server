from fastapi import APIRouter, WebSocket

from app.api.deps import (
    CacheDep,
    KoreanOcrDep,
    MetricsDep,
    OcrDep,
    OcrGateDep,
    SessionDep,
    SettingsDep,
    SubtitleDep,
    TranslatorDep,
)
from app.api.websocket import serve_websocket
from app.services.screen import ScreenServices
from app.services.stream import StreamHandler

router = APIRouter(tags=["stream"])


@router.websocket("/stream")
async def stream(
    ws: WebSocket,
    settings: SettingsDep,
    engine: OcrDep,
    korean_engine: KoreanOcrDep,
    gate: OcrGateDep,
    translator: TranslatorDep,
    cache: CacheDep,
    sessions: SessionDep,
    subtitles: SubtitleDep,
    metrics: MetricsDep,
) -> None:
    """실시간 화면 번역 (TRN-03). 메시지 규격은 app/services/stream.py 참고.

    요청 제한은 연결 단위로 센다. 프레임은 최신 것만 처리하므로 몰려도 쌓이지 않는다.
    """
    svc = ScreenServices(
        settings,
        engine,
        translator,
        cache,
        sessions,
        subtitles,
        metrics,
        ocr_gate=gate,
        korean_engine=korean_engine,
    )
    await serve_websocket(ws, StreamHandler(ws, svc))
