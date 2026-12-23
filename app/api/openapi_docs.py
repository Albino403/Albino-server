"""Swagger(/docs)·OpenAPI 첫 화면에 보이는 서버 소개와 태그 설명 (#100).

API 계약(경로·필드)이 아니라 사람이 읽는 설명이다.
바꾸면 scripts/export_openapi.py 를 다시 실행한다.
"""

# 마크다운 표 줄은 나눌 수 없어 이 파일만 줄 길이 검사를 끈다
# ruff: noqa: E501

DOCS_BASE = "https://github.com/Albino403/Albino-server/blob/main/docs"

DESCRIPTION = f"""
게임·영상 화면 속 영어를 인식(OCR)해 **한국어로 번역**하고, 원래 위치(bbox)와 함께 돌려주는
알비노 Flutter 데스크톱 앱의 서버입니다.

## 처리 흐름

1. 앱이 화면을 캡처해 `POST /api/v1/screen-translations` (또는 WebSocket `/api/v1/stream`)로 보낸다.
2. 서버가 글자 줄과 위치를 찾고(OCR), 영어 문장을 한국어로 번역한다.
3. 앱은 받은 `bbox` 자리에 `translatedText` 를 덮어 그린다.

`bbox` 는 **보낸 이미지 기준 픽셀, 원점은 왼쪽 위**입니다. 이미지는 메모리에서만 처리하고 저장하지 않습니다.

## 접속 토큰

서버에 `APP_TOKEN` 이 설정돼 있으면(학교 서버) 앱 API 는 `X-App-Token` 헤더가 필요합니다.
이 화면에서 직접 호출하려면 오른쪽 위 **Authorize** 에 토큰을 넣으세요. 시연 Mac 서버는 토큰이 없습니다.
`/health` 는 토큰 없이 부를 수 있습니다.

## 오류 형식

모든 오류는 같은 모양입니다: `{{"error": {{"code": "UPPER_SNAKE_CODE", "message": "..."}}}}`.
`429 RATE_LIMITED` 는 `Retry-After` 헤더(초)를 함께 보냅니다.
화면 번역은 번역기가 느리거나 장애여도 200 이고, 번역 못 한 줄만 `translatedText: null` + `error` 입니다.

## WebSocket `/api/v1/stream` (이 화면에 나오지 않음)

Swagger 는 WebSocket 을 표시하지 못해 여기 적습니다. 연결을 유지한 채 프레임을 계속 보내는 실시간 화면 번역이며,
처리가 밀리면 **최신 프레임만** 처리합니다. 접속 토큰은 연결할 때 같은 `X-App-Token` 헤더로 보냅니다.

| 방향 | 메시지 |
|---|---|
| 앱 → 서버 | `{{"type": "start", "targetLanguage": "ko", "sessionId"?, "sourceLanguage"?, "mode"?, "minConfidence"?}}` |
| 앱 → 서버 | `{{"type": "frame", "frameId": "..."}}` 바로 다음에 이미지(PNG·JPEG) 바이너리 1개 |
| 앱 → 서버 | `{{"type": "stop"}}` (세션 기록·방송 자막을 지운다) |
| 서버 → 앱 | `{{"type": "result", ...}}` 본문은 `POST /screen-translations` 응답과 같다 |
| 서버 → 앱 | `{{"type": "error", "frameId": "..." 또는 null, "error": {{"code", "message"}}}}` |

요청 제한·토큰 오류는 `error` 메시지를 보낸 뒤 1008 로 닫습니다.

## 더 보기

- [Flutter 연동 합의]({DOCS_BASE}/flutter-integration.md)
- [서버 동작 원리]({DOCS_BASE}/architecture.md)
- [OBS 자막 화면]({DOCS_BASE}/overlay.md)
"""

TAGS = [
    {"name": "health", "description": "서버·엔진 상태. 앱 시작 때와 연결 확인에 쓴다."},
    {
        "name": "screen-translations",
        "description": "**앱의 기본 흐름.** 캡처 한 장 → 글자 인식 + 번역 + 위치를 한 번에.",
    },
    {"name": "ocr", "description": "글자 인식만 (번역 없음). OCR 결과를 따로 확인할 때."},
    {"name": "translations", "description": "문장 번역만 (이미지 없음)."},
    {"name": "sessions", "description": "번역을 멈출 때 세션 기록을 지운다."},
    {
        "name": "subtitles",
        "description": (
            "OBS 방송 자막(확장 제안)과 시청자 낭독 페이지(선택 기능, 기본 꺼짐). "
            "앱의 화면 번역에는 필요 없다."
        ),
    },
]
