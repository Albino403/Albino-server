"""/metrics: Prometheus 가 수집하는 주소 (#79). /api/v1 밖, OpenAPI 에 넣지 않는다."""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response

from app.api.deps import MetricsDep, require_metrics_access
from app.services.metrics import CONTENT_TYPE_LATEST

router = APIRouter()


@router.get(
    "/metrics",
    include_in_schema=False,
    dependencies=[Depends(require_metrics_access)],
)
async def metrics(request: Request, metrics: MetricsDep) -> Response:
    state = request.app.state
    # 엔진 상태·개수는 수집할 때 읽는다
    metrics.set_engines(
        [
            ("ocr", state.ocr_engine.name, state.ocr_engine.ready),
            ("translator", state.translator.provider, state.translator.ready),
        ]
    )
    metrics.cache_entries.set(len(state.translation_cache))
    metrics.sessions.set(len(state.session_store))
    return Response(metrics.render(), media_type=CONTENT_TYPE_LATEST)
