from fastapi import APIRouter

from app.api.deps import OcrDep, SettingsDep, SttDep, TranslatorDep
from app.schemas.health import HealthResponse, OcrStatus, SttStatus, TranslatorStatus

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health(
    settings: SettingsDep, ocr: OcrDep, translator: TranslatorDep, stt: SttDep
) -> HealthResponse:
    ready = [ocr.ready, translator.ready]
    status = "ok" if all(ready) else "degraded" if any(ready) else "down"
    return HealthResponse(
        status=status,
        version=settings.version,
        mock_mode=settings.mock_mode,
        ocr=OcrStatus(ready=ocr.ready, engine=ocr.name),
        translator=TranslatorStatus(ready=translator.ready, provider=translator.provider),
        stt=SttStatus(ready=stt.ready, engine=stt.name),
    )
