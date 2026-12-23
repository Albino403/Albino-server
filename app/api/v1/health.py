from fastapi import APIRouter

from app.api.deps import OcrDep, SettingsDep, SttDep, TranslatorDep
from app.schemas.health import HealthResponse, OcrStatus, SttStatus, TranslatorStatus

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse, summary="서버 상태 확인")
async def health(
    settings: SettingsDep, ocr: OcrDep, translator: TranslatorDep, stt: SttDep
) -> HealthResponse:
    """OCR 엔진·번역기가 준비됐는지 알려 준다. 토큰·요청 제한 없이 부를 수 있다.

    - `status`: 둘 다 준비 `ok`, 하나만 `degraded`, 둘 다 안 됨 `down`
    - `mockMode`: true 면 실제 엔진 대신 고정된 가짜 결과를 돌려준다 (앱 연동 테스트용)
    - `stt` 는 선택 기능(음성 자막)이라 `status` 계산에 넣지 않는다
    """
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
