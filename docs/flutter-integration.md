# Flutter 연동 (#8)

Flutter 앱과 서버를 실제로 연결하기 위한 합의 항목, 현재 서버 값, 왕복 지연 측정 방법.
API 계약의 기준 파일은 [`openapi.json`](openapi.json) (FastAPI 가 자동 생성, `scripts/export_openapi.py`).
서버를 띄우면 `http://<서버 IP>:8000/docs` 에서 같은 내용을 볼 수 있다.

## 합의 항목과 현재 서버 값

| 항목 | 현재 서버 | 합의 |
| --- | --- | --- |
| 주소 | 개발: `http://<서버 PC IP>:8000`, base path `/api/v1` | ☐ |
| 접속 토큰 (#91) | 서버에 `APP_TOKEN` 이 설정돼 있으면(학교 서버 등 외부 서버) 모든 요청과 WS 연결에 `X-App-Token: <값>` 헤더를 보낸다. 없거나 틀리면 401 `UNAUTHORIZED` (WS 는 오류 메시지 후 1008). 값은 `--dart-define` 으로 넣고 로그·저장소에 남기지 않는다. 로컬 서버는 비어 있어 헤더가 없어도 된다 | ☐ |
| 이미지 전송 | `multipart/form-data` 의 `image` 파일, PNG 또는 JPEG, 최대 5MB (`MAX_IMAGE_BYTES`) | ☐ |
| 좌표 | 보낸 이미지 기준 픽셀, 원점 왼쪽 위, `bbox: {x, y, width, height}`. 영역 캡처면 그 영역 기준이고 화면 오프셋·DPI 는 Flutter 가 더한다 | ☐ |
| 여러 줄 블록 | 두 줄로 나뉜 한 문장(자막·대화)은 블록 하나로 온다 (#119). `text` 는 줄을 공백으로 이은 한 문장, `bbox` 는 두 줄을 감싸는 상자. 번역문은 그 상자 안에서 줄바꿈해 그린다 (지금 `overlay_renderer.cpp` 가 그렇게 한다). 필드 변화는 없다 | ☐ |
| 요청 짝 맞추기 | `frameId` (OCR·통합), `requestId` (번역) 를 그대로 돌려준다. 늦게 온 응답은 앱이 버린다 | ☐ |
| 중복 화면 | `sessionId` 를 보내면 같은 이미지는 OCR 생략 (`skipped: true`). 바뀐 문장만 `changed: true` | ☐ |
| 번역 종료 | 번역을 멈추면 WS `/stream` 에 `stop` 을 보내거나 `DELETE /sessions/{sessionId}` 를 부른다. 서버가 방송 자막을 지운다 (#61) | ☐ |
| 자막 웹 주소 (확장 제안) | 앱 실행 시 무작위 `sessionId`(UUID) 하나를 만들어 `/stream`(또는 `/screen-translations`)에 보내고, `http://localhost:8000/overlay/<sessionId>` 를 사용자에게 보여 준다 ([overlay.md](overlay.md)). 항상 켜져 있다 | ☐ |
| 선택 기능 (이번 범위 밖) | 음성 자막 WS `/audio-stream`, 낭독 주소 `GET /api/v1/subtitles/{sessionId}/read-url` 은 **서버 기본값에서 꺼져 있다** (#66). 꺼져 있으면 `/audio-stream` 은 `NOT_FOUND` 오류 메시지 후 1008 로 닫히고, 낭독 주소는 404 `NOT_FOUND`. `/health` 의 `stt.engine` 은 `disabled`. **앱에서 호출하지 않는다.** 쓰려면 서버 `.env` 에 `ENABLE_AUDIO_STREAM=true` / `ENABLE_READ_PAGE=true` ([stt-poc.md](stt-poc.md), [read-page.md](read-page.md)) | ☐ |
| 사용자 용어집 (#104) | `/screen-translations` 의 `glossary` 에 JSON 문자열 `[{"source": "Captain", "target": "대장"}]` 을 보낸다. 최대 200개, 단어마다 1~100자, source 는 대소문자를 구분한다. 형식이 틀리면 400 `INVALID_REQUEST`, 개수·길이 초과면 413 `PAYLOAD_TOO_LARGE`. 보내지 않으면 전과 같다. WS `/stream` 은 받지 않는다 | ☐ |
| 오류 형식 | `{"error": {"code", "message"}}`. 코드 표는 [README](../README.md#오류) | ☐ |
| 번역 실패·시간 초과 | 화면 번역(`/screen-translations`, WS `/stream`)은 번역기가 느리거나 장애여도 **200**. 번역 못 한 block 만 `translatedText: null` + `error`(`TIMEOUT` / `PROVIDER_UNAVAILABLE`) → 그 문장은 원문 유지. 번역은 최대 1.5초 (#64) | ☐ |
| 요청 제한 | IP 당 분당 120회, 넘으면 429 + `Retry-After`(초) | ☐ |
| 디버그 시간 | 응답 `timings` (decodeMs, ocrMs, translateMs, totalMs) | ☐ |
| 기본 흐름 | 통합(`/screen-translations`) vs 분리(`/ocr` → `/translations`) → 아래 측정으로 결정 | ☐ |

Flutter 팀과 다르게 정해지면 서버를 고치고 `openapi.json` 을 다시 만든다.

## 왕복 지연 측정

앱 PC(또는 서버와 같은 와이파이의 다른 PC)에서 실행한다. 앱처럼 이미지를 인코딩해 보내고 단계별로 나눠 잰다.

```bash
uv run python scripts/latency_probe.py --url http://<서버 IP>:8000                 # PNG, 통합·분리 비교
uv run python scripts/latency_probe.py --url http://<서버 IP>:8000 --format jpeg   # JPEG
uv run python scripts/latency_probe.py --url http://<서버 IP>:8000 --images "shots/*.png"  # 실제 캡처
```

- `sessionId` 를 보내지 않아 매번 OCR 한다 (중복 생략이 없는 최악 기준).
- "네트워크·기타" = 클라이언트가 잰 왕복 - 서버가 응답에 적은 처리 시간 (전송·직렬화·대기).
- 실제 앱 기준 최종 수치는 Flutter 쪽에서 캡처 → 표시까지 재서 아래 표에 더한다.

### 결과

**기준 (같은 PC, 네트워크 없음)** — Apple M3 Pro, macOS, PaddleOCR PP-OCRv6_small (CPU), 번역은 mock (0ms),
합성 테스트 이미지 12장(1280×720) × 2회:

| 단계 | 통합 중앙값 ms | 통합 p90 ms | 분리 중앙값 ms | 분리 p90 ms |
| --- | --- | --- | --- | --- |
| 인코딩 (PNG) | 19 | 32 | 18 | 32 |
| 디코딩 (서버) | 6 | 6 | 6 | 6 |
| OCR (서버) | 676 | 874 | 715 | 853 |
| 번역 (서버) | 0 | 0 | 0 | 0 |
| 네트워크·기타 | 2 | 3 | 4 | 5 |
| **합계** | **696** | **884** | **744** | **864** |

- JPEG 로 보내면 인코딩이 19ms → 2ms. 정확도 영향은 실제 스크린샷으로 확인 필요 (#7).
- 번역(실제 공급자)과 와이파이 전송이 더해지면 늘어난다. 분리 흐름은 HTTP 요청이 두 번이라 네트워크 시간이 두 배.

**재측정 (2026-12-22, `OCR_MAX_SIDE=640` 기본값, #57)** — 같은 Mac, PaddleOCR 3.3.1 / paddleocr 3.8.0, 번역 mock,
`RATE_LIMIT_PER_MINUTE=0`, 같은 이미지 12장 × 3회 (흐름마다 36프레임, 3초 초과 0회):

| 단계 | PNG 통합 중앙값 / p90 | PNG 분리 중앙값 / p90 | JPEG 통합 중앙값 / p90 | JPEG 분리 중앙값 / p90 |
| --- | --- | --- | --- | --- |
| 인코딩 (앱) | 18 / 32 | 18 / 32 | 1 / 2 | 1 / 1 |
| 디코딩 (서버) | 5 / 6 | 5 / 6 | 1 / 1 | 1 / 1 |
| OCR (서버) | 336 / 522 | 345 / 514 | 330 / 499 | 330 / 495 |
| 번역 (서버) | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| 네트워크·기타 | 2 / 3 | 4 / 4 | 2 / 3 | 3 / 4 |
| **합계** | **355 / 532** | **365 / 536** | **335 / 503** | **334 / 500** |

- 640px 축소로 OCR 이 약 2배 빨라졌다 (중앙값 676 → 336ms). 정확도는 [demo-rehearsal.md](demo-rehearsal.md) 기록 참고.
- 같은 PC 에서는 통합·분리 차이가 10ms 안쪽. 와이파이에서는 분리 흐름의 요청 2번이 차이를 만든다.
- 번역 몫은 최대 1.5초로 묶여 있어 (#64) 최악도 약 0.5 + 1.5 = 2초 + 와이파이 전송. 실제 번역기 지연은 #3.
- **요청 제한 주의:** 기본 `RATE_LIMIT_PER_MINUTE=120` 에서 이 측정이 429 로 멈췄다. 앱이 1초에 1장을 보내면
  통합은 분당 60회, 분리는 120회(한계). 캡처 주기를 정할 때 함께 정해야 한다 (#10).

<!-- TODO(#8): 아래는 Flutter 팀과 함께 채운다 -->

| 환경 | 흐름 | 캡처·인코딩 | 전송 | OCR | 번역 | 응답·표시 | 합계 | 3초 이내 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 앱 PC → 서버 PC (와이파이) | 통합 | | | | | | | |
| 앱 PC → 서버 PC (와이파이) | 분리 | | | | | | | |

**결정:** 측정 전. 통합은 요청 한 번이라 지연이 짧고, 분리는 단계별로 따로 고치기 쉽다.
