---
name: add-endpoint
description: FastAPI HTTP 엔드포인트(/api/v1)를 추가하거나 요청·응답 형식을 바꾼다. 세션, 방송 자막 스트림, 지원 언어, 용어집 같은 새 라우트를 만들 때 사용.
---

# 엔드포인트 추가

## 절차

0. 노션 `알비노` 페이지의 범위를 확인한다. 범위 밖(음성·TTS·외부 시청자 페이지)이면 사용자에게 먼저 묻는다.
1. 노션 API 명세서에 정의된 엔드포인트면 그 요청·응답 형식을 그대로 따른다. 명세에 없거나 다르게 해야 하면 사용자에게 먼저 알린다.
2. 스키마부터: `app/schemas/<리소스>.py`. `CamelModel` 을 상속하고, 리스트·문자열에 `Field` 제한을 건다
   (`TranslationRequest` 참고: items 최대 50개, text 최대 1,000자).
3. 라우터: `app/api/v1/<리소스>.py` 에 `router = APIRouter(tags=["<리소스>"])`, `app/api/v1/router.py` 에 등록.
4. 엔진·캐시·설정은 `app/api/deps.py` 의 `*Dep` 타입으로만 받는다. 전역 변수 금지.
5. 로직은 `app/services/` 에 두고 라우트는 얇게. 기존 `recognize_frame`(OCR·중복 생략), `translate_with_cache`(캐시·재시도)를 재사용한다.
6. 오류는 `AppError` 로 던진다. 검증 오류는 이미 400 `INVALID_REQUEST` (개수·길이 초과는 413) 로 바뀐다.
   데코레이터에 `responses=error_responses(...)` 로 반환할 수 있는 오류 상태를 적는다 (OpenAPI 문서용).
7. multipart 폼 필드는 `Form(alias="camelCase")`. 이미지는 `read_upload`·`decode_image` 로 메모리에서만 처리한다.
8. 요청의 `frameId`, `requestId` 같은 식별자는 응답에 그대로 돌려준다.
9. 테스트 (`tests/`): mock 모드 정상 응답, 라우트가 반환할 수 있는 오류 코드 각각, JSON 키가 camelCase 인지.
10. README 의 API 표를 고친다.
11. `uv run python scripts/export_openapi.py` 로 `docs/openapi.json` 을 다시 만들어 함께 커밋한다
    (`tests/test_openapi.py` 가 최신인지 확인한다).

## 주의

- 응답 형식이 바뀌면 앱(클라이언트) 팀 코드가 깨진다. PR 본문과 마지막 보고에 반드시 적는다.
- 실시간 전달은 WS `/stream` (`app/services/stream.py`) 이 있다. 새 실시간 채널(음성 자막 등)은 같은 방식(type 으로 구분하는 JSON + 바이너리)을 따른다.
- 자막·낭독용 출력은 브라우저 소스와 화면낭독기가 읽는다. 순수 텍스트, 안정적인 ID, 타임스탬프를 쓰고
  텍스트 필드에 HTML 이나 장식 문자를 넣지 않는다.
