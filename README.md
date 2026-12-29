# Albino Server

> 영어로 된 게임·영상 화면을 실시간으로 인식해서, **원래 위치에 한국어 번역을 겹쳐 보여주는** 화면 번역 서비스의 백엔드

<p>
  <img alt="Python" src="https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white">
  <img alt="PaddleOCR" src="https://img.shields.io/badge/OCR-PaddleOCR-0062B0">
  <a href="https://github.com/Albino403/Albino-server/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/Albino403/Albino-server/actions/workflows/ci.yml/badge.svg"></a>
</p>

## 소개

해외 게임을 하거나 자막 없는 영상을 볼 때, 화면 속 영어(메뉴, 간판, NPC 대화, 자막)를 하나하나 번역기에 옮겨 적기는 번거롭습니다.

**Albino**는 Windows 데스크톱 앱(Flutter)이 화면을 캡처하면, 서버가 영어 문장과 그 위치를 찾아 한국어로 번역하고,
앱이 **원래 글자가 있던 자리에 번역문을 투명 오버레이로 덮어** 보여줍니다. 게임이나 영상을 멈추지 않고 그대로 읽을 수 있습니다.

이 저장소는 그중 **OCR + 번역을 담당하는 백엔드 서버**입니다.

## 동작 흐름

전체 구조·처리 순서·오류 처리·메모리 상태는 [docs/architecture.md](docs/architecture.md) 에 정리되어 있습니다.

```mermaid
sequenceDiagram
    participant App as Flutter 앱 (Windows)
    participant API as Albino Server
    participant OCR as PaddleOCR
    participant TR as 번역기 (DeepL / OpenAI)

    App->>App: 화면 캡처 (0.5~1초 주기)
    App->>API: POST /api/v1/screen-translations (이미지)
    API->>OCR: 문자 인식
    OCR-->>API: 문장 + 좌표(bbox) + 신뢰도
    API->>API: 저신뢰 결과 제거, 번역 캐시 확인
    API->>TR: 캐시에 없는 문장만 묶어서 번역
    TR-->>API: 한국어 번역
    API-->>App: 원문 + 번역문 + 원본 기준 좌표
    App->>App: 투명 오버레이로 번역문 표시
```

- 서버는 **원본 프레임 기준 픽셀 좌표**만 돌려주고, 화면 위치 변환과 오버레이 표시는 앱이 맡습니다.
- 캡처 이미지는 메모리에서만 처리하고 **저장하지 않습니다.** 번역 API 키도 서버에만 둡니다.
- 목표: 캡처부터 번역 표시까지 **3초 이내**

## 주요 기능

| 기능 | 설명 | 상태 |
| --- | --- | --- |
| 문자·좌표 인식 | 캡처 이미지에서 영어 문장, 신뢰도, 위치(bbox) 추출 | ✅ PaddleOCR 연동 ([#1](https://github.com/Albino403/Albino-server/issues/1)) |
| 문장 단위 묶기 | 같은 줄의 단어를 하나의 문장으로 합쳐 자연스럽게 번역 | ✅ |
| 여러 줄 문장 합치기 | 두 줄로 나뉜 자막·대화를 블록 하나로 합쳐 한 문장으로 번역 (`OCR_MERGE_LINES`, #119) | ✅ |
| 묶음 번역 + 캐시 | 여러 문장을 한 번에 번역하고, 이미 번역한 문장은 재사용 | ✅ DeepL·OpenAI 연결 ([#4](https://github.com/Albino403/Albino-server/issues/4)), 최종 선정은 측정 후 ([#3](https://github.com/Albino403/Albino-server/issues/3)) |
| 중복 화면 건너뛰기 | 같은 화면이 반복되면 OCR을 생략하고 새로 나온 문장만 처리 (`sessionId` 필요, 10분 미사용 시 세션 삭제) | ✅ [#5](https://github.com/Albino403/Albino-server/issues/5) |
| 이미지·오디오 미저장 | 화면 이미지·소리는 메모리에서만 처리하고 디스크·로그에 남기지 않음 (테스트로 확인) | ✅ [#37](https://github.com/Albino403/Albino-server/issues/37) ([docs/privacy.md](docs/privacy.md)) |
| Mock 모드 | 고정 응답으로 앱 팀이 서버 완성 전에 연동 개발 | ✅ |
| 실시간 스트림 (WebSocket) | 프레임을 연속으로 보내고 결과를 바로 받기, 밀리면 최신 프레임만 처리 | ✅ [#11](https://github.com/Albino403/Albino-server/issues/11) |
| 문맥·분야별 번역 | 직전 문장을 참고하고, `mode`(general·game·education)에 맞는 말투로 번역 | ✅ [#12](https://github.com/Albino403/Albino-server/issues/12) |
| 고유명사 일관성 | 같은 세션에서 한 번 정한 이름·지명 번역을 계속 유지 (OpenAI 사용 시 자동 학습) | ✅ [#13](https://github.com/Albino403/Albino-server/issues/13) |
| 사용자 용어집 | `/translations`, `/screen-translations` 의 `glossary` 로 지정한 단어 번역을 우선 적용 (DeepL 은 용어집 기능, OpenAI 는 프롬프트) | ✅ [#16](https://github.com/Albino403/Albino-server/issues/16) |
| 원본 언어 자동 감지 | 블록마다 `language` 표시, `sourceLanguage=auto` 면 OCR 이 읽는 언어(영어·일본어·중국어·프랑스어·독일어·스페인어 등 라틴 문자)를 모두 번역하고 화면의 한국어는 그대로. 악센트 문자가 보이는 라틴 문자 화면은 DeepL 이 언어를 판별 | ✅ [#14](https://github.com/Albino403/Albino-server/issues/14) [#131](https://github.com/Albino403/Albino-server/issues/131) |
| 기울어진·뒤집힌 글자 | 간판처럼 기운 글자, 세로·거꾸로 된 글자도 인식하고 기운 상자(`polygon`)와 각도(`angle`)를 반환 | ✅ [#17](https://github.com/Albino403/Albino-server/issues/17) |
| 실시간 음성 자막 (선택 기능) | 소리 → 음성 인식(Whisper 로컬) → 번역 자막, 말하는 중에는 원문 미리보기. 이번 범위 밖이라 코드만 유지, 기본 꺼짐 (`ENABLE_AUDIO_STREAM=true` 로 켬, [#66](https://github.com/Albino403/Albino-server/issues/66)) | ✅ [#15](https://github.com/Albino403/Albino-server/issues/15) ([docs/stt-poc.md](docs/stt-poc.md)) |
| 시청자용 낭독 페이지 (선택 기능) | 이번 범위 밖(외부 공개는 추후 검토)이라 코드만 유지, 기본 꺼짐 (`ENABLE_READ_PAGE=true` 로 켬, [#66](https://github.com/Albino403/Albino-server/issues/66)). 시각장애인 시청자가 `/read/<token>` 을 열면 번역문을 화면낭독기가 자동으로 읽고, 버튼으로 브라우저 TTS 도 (다른 기기에서 열림, 읽기 전용 토큰) | ✅ [#52](https://github.com/Albino403/Albino-server/issues/52) ([docs/read-page.md](docs/read-page.md)) |
| 방송 자막 주소 (확장) | `/overlay/<sessionId>` 를 OBS 브라우저 소스로 올리면 화면 새 문장·음성 자막 번역이 실시간으로 뜸 (기본은 이 PC 에서만) | ✅ [#51](https://github.com/Albino403/Albino-server/issues/51) ([docs/overlay.md](docs/overlay.md)) |
| 방송 직접 송출 (앱) | 앱이 유튜브·치지직으로 RTMP 송출하고 송출 영상에 번역 자막을 합성. 서버는 지금 API 그대로 쓰고, 스트림 키는 서버로 보내지 않음 | 📋 Albino-client [#43](https://github.com/Albino403/Albino-client/issues/43)~[#48](https://github.com/Albino403/Albino-client/issues/48) (송출 [#47](https://github.com/Albino403/Albino-client/issues/47)), 송출 중 지연 측정 [#86](https://github.com/Albino403/Albino-server/issues/86) |
| 모니터링 | `/metrics`(Prometheus) + Grafana 대시보드로 지연 p50/p95, 처리량, 캐시 적중률, 오류 확인. 기본 꺼짐 (`ENABLE_METRICS=true`), Docker Compose 로 실행 | ✅ [#79](https://github.com/Albino403/Albino-server/issues/79) ([docs/monitoring.md](docs/monitoring.md)) |

✅ 완료 · 🚧 진행 중 · 📋 예정 — 전체 작업은 [Issues](https://github.com/Albino403/Albino-server/issues)에서 확인할 수 있습니다.

## OCR 성능

PP-OCRv6 small 모델로 화면을 긴 변 1280px 로 줄여 인식합니다 (`OCR_MAX_SIDE=1280`, 좌표는 원본 기준).
실제 게임·영상 스크린샷 13장에서 자막·대화창은 100%, 게임 메뉴는 문자 96% 를 읽고, 화면 한 장에 **CPU만으로 약 0.7초**입니다 (Apple Silicon Mac, [#7](https://github.com/Albino403/Albino-server/issues/7)).
640px 로 줄이면 0.24초로 빠르지만, 1080p 화면의 작은 메뉴 글자를 대부분 놓칩니다 (메뉴 45%). 자막·대화창만 보낼 때는 640 도 충분합니다.
1440p·4K 화면은 `OCR_MIN_SCALE=0.375` 로 덜 줄이는 옵션이 있습니다 (기본 꺼짐, [#65](https://github.com/Albino403/Albino-server/issues/65)).

| 모델 | 처리 시간 | 정확도 |
| --- | --- | --- |
| PP-OCRv6 medium (기본 모델) | 2.4초 | 36/36 |
| PP-OCRv6 small, 원본 크기 | 0.64초 | 36/36 |
| PP-OCRv6 small, 640 축소 (#57 ~ #7 기본값) | 0.29초 | 35/36 |
| PP-OCRv6 tiny | 0.29초 | 35/36 |

자세한 측정 방법과 결과: [docs/ocr-poc.md](docs/ocr-poc.md). 시연 서버는 이 Mac 에서 돌린다 (#81). 서버를 Windows 로 옮길 때의 측정 절차: [docs/windows-measurement.md](docs/windows-measurement.md)

## 기술 스택

| 구분 | 사용 |
| --- | --- |
| 서버 | Python 3.11, FastAPI, Uvicorn |
| OCR | PaddleOCR (PP-OCRv6) |
| 음성 인식 | faster-whisper (Whisper base.en, 로컬) |
| 번역 | DeepL 또는 OpenAI (비교 후 선정), 서버 메모리 LRU 캐시 |
| 모니터링 | Prometheus, Grafana (Docker Compose, 선택) |
| 개발 도구 | uv, ruff, pytest, GitHub Actions |
| 클라이언트 | Flutter (Windows), 별도 저장소 |

## API

Base path `/api/v1` · **API 문서(누구나 보기): https://albino403.github.io/Albino-server/** (main 머지 때 자동 갱신, 보기 전용, #102)

서버 실행 후 `http://localhost:8000/docs` 에서도 전체 문서를 볼 수 있습니다.
Swagger 화면에서 바로 호출해 볼 수 있고, `APP_TOKEN` 을 켠 서버(학교 서버)는 오른쪽 위 **Authorize** 에 토큰을 넣습니다. WebSocket `/stream` 메시지 형식은 Swagger 첫 화면 소개 글에 있습니다 (#100).
API 계약 파일은 [`docs/openapi.json`](docs/openapi.json), Flutter 연동 합의·지연 측정은 [`docs/flutter-integration.md`](docs/flutter-integration.md).

| 메서드 | 경로 | 설명 |
| --- | --- | --- |
| GET | `/health` | 서버·OCR·번역기·음성 인식 상태 |
| POST | `/ocr` | 이미지 → 문장, 신뢰도, bbox |
| POST | `/translations` | 문장 묶음 번역 |
| POST | `/screen-translations` | OCR + 번역을 한 번에 |
| DELETE | `/sessions/{sessionId}` | 번역 세션 종료 (직전 프레임 기록 삭제) |
| WS | `/stream` | 실시간 화면 번역: `start` → (`frame` + 이미지 바이너리)… → `stop`, 결과는 screen-translations 와 같은 본문 |
| GET | `/subtitles/{sessionId}/events` | 자막 웹 주소용 실시간 자막 (Server-Sent Events, 기본은 이 PC 에서만) |
| GET | `/subtitles/{sessionId}/read-url` | 시청자용 낭독 주소 발급 (이 PC 에서만) |
| GET | `/read/{token}/events` | 낭독 페이지용 실시간 자막 (SSE, 지난 자막 먼저) |
| GET | `/read/{token}` | 낭독 페이지 HTML (`/api/v1` 밖, [docs/read-page.md](docs/read-page.md)) |
| GET | `/overlay/{sessionId}` | 자막 화면 HTML (`/api/v1` 밖, 옵션은 [docs/overlay.md](docs/overlay.md)) |
| WS | `/audio-stream` | 실시간 음성 자막: `start` → 16kHz mono 16-bit PCM 바이너리… → `stop`, 서버는 `partial`(원문)·`final`(원문+번역, 시각) |

<details>
<summary>응답 예시 — <code>POST /screen-translations</code></summary>

```json
{
  "frameId": "f-000123",
  "imageWidth": 1280,
  "imageHeight": 720,
  "blocks": [
    {
      "id": "b1",
      "text": "Welcome, adventurer!",
      "translatedText": "환영합니다, 모험가님!",
      "confidence": 0.97,
      "bbox": { "x": 412, "y": 588, "width": 356, "height": 38 }
    }
  ],
  "timings": { "decodeMs": 8, "ocrMs": 412, "translateMs": 230, "totalMs": 655 }
}
```

</details>

### 오류

모든 오류는 `{"error": {"code": "PAYLOAD_TOO_LARGE", "message": "..."}}` 형식입니다.

| 상태 | 코드 | 언제 |
| --- | --- | --- |
| 400 | `INVALID_REQUEST` | 필수 값 누락, 형식 오류 |
| 400 | `UNSUPPORTED_LANGUAGE` | 지원하지 않는 언어 (원본은 DeepL 원본 언어 30개 가까이, 번역 언어는 ko·ja (#137, ja 면 한국어 인식 모델로 읽음 #139), 원본과 번역 언어가 같아도 거절. 음성 자막 원본은 en) |
| 401 | `UNAUTHORIZED` | 서버에 `APP_TOKEN` 이 설정돼 있는데 `X-App-Token` 헤더가 없거나 틀림 (OCR·번역·화면 번역·세션, WS 는 1008 로 닫힘) |
| 403 | `FORBIDDEN` | 다른 PC 에서 자막 주소 접근 (`OVERLAY_ALLOW_REMOTE=false`) |
| 404 | `NOT_FOUND` | 낭독 주소의 세션이 없음 (방송 전, 서버 재시작으로 주소 바뀜), 꺼진 선택 기능(낭독 페이지·음성 자막) 사용 |
| 413 | `PAYLOAD_TOO_LARGE` | 이미지 5MB 초과, 번역 문장 50개 또는 1,000자 초과 |
| 415 | `UNSUPPORTED_MEDIA_TYPE` | PNG·JPEG 가 아님 |
| 422 | `IMAGE_DECODE_FAILED` | 이미지를 읽을 수 없음 |
| 429 | `RATE_LIMITED` | IP 당 분당 120회 초과 (`Retry-After` 헤더로 대기 초 안내, `/health` 제외) |
| 429 | `TOO_MANY_VIEWERS` | 낭독 페이지 세션당 동시 접속 수(`READ_MAX_VIEWERS`, 기본 100) 초과 |
| 500 | `INTERNAL_ERROR` | 서버 내부 오류 |
| 503 | `OCR_UNAVAILABLE` / `PROVIDER_UNAVAILABLE` | OCR 엔진·번역기 사용 불가 (번역은 0.2초 쉬고 1회 재시도 후). 화면 번역은 아래 참고 |
| 504 | `TIMEOUT` | OCR 10초 초과(차례를 기다린 시간 포함, OCR 은 한 번에 하나만 돈다 #106), 번역 호출 1초 또는 요청 전체 번역 1.5초 초과. 화면 번역은 아래 참고 |

제한 값은 `.env` 의 `RATE_LIMIT_PER_MINUTE`, `OCR_TIMEOUT_SECONDS`, `TRANSLATION_*` 로 바꿀 수 있습니다.

일부 문장만 번역에 실패하면(번역기 응답이 잘못됐거나 특정 문장을 거절) 요청은 **200** 으로 성공하고,
실패한 문장만 `translatedText: null` + `error: "PROVIDER_UNAVAILABLE"` 이 됩니다 (`/translations` 의 item,
`/screen-translations`·WS 의 block). 앱은 그 문장의 원문을 그대로 둡니다.

번역기 자체가 장애이거나 시간 안에 끝나지 않으면:

- `/translations`: 503 `PROVIDER_UNAVAILABLE` / 504 `TIMEOUT`
- `/screen-translations`, WS `/stream`: **200**. OCR 결과(문장·좌표)와 캐시에 있던 번역은 그대로 오고,
  번역하지 못한 문장만 `translatedText: null` + `error: "TIMEOUT"` 또는 `"PROVIDER_UNAVAILABLE"` (#64)

번역 시간은 3초 목표(NFR-01)에 맞춰 묶여 있습니다. 호출 1회 `TRANSLATION_TIMEOUT_SECONDS=1`, 재시도
`TRANSLATION_MAX_RETRIES=1`, 요청 하나의 번역 전체(재시도·나눠 보내기 포함) `TRANSLATION_DEADLINE_SECONDS=1.5`.
DeepL 은 25~30초 쉬면 연결을 끊어 다음 번역이 1초를 넘기므로, 서버가 켜져 있는 동안 항상 15초마다
사용량 조회(글자 수 안 씀)로 연결을 살려 둡니다 (`TRANSLATOR_KEEPALIVE_SECONDS=15`, 0 이면 끔, #121, #123).

| 단계 | 몫 |
| --- | --- |
| 캡처·인코딩·전송 (앱 ↔ 서버) | 약 0.3~0.5초 |
| OCR (긴 변 1280px) | 약 0.5~1.5초 (같은 화면이 이어지면 바뀐 영역만 0.2초 안팎) |
| 번역 (최악) | 1.5초 |
| 오버레이 그리기·여유 | 약 0.2~0.4초 |

## 빠른 시작

```bash
# uv 설치: macOS `brew install uv` / Windows `winget install astral-sh.uv`
uv sync                    # PaddleOCR 까지: uv sync --group ocr, Whisper 까지: --group stt
cp .env.example .env
uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

- 기본은 **Mock 모드**(고정 응답)입니다. 실제 OCR은 `uv sync --group ocr` 후 `.env` 에서 `MOCK_MODE=false` 로 바꾸세요.
  실제 번역은 `.env` 에 `TRANSLATOR_PROVIDER=deepl` (또는 `openai`)과 해당 API 키를 넣습니다.
  서버가 시작할 때 키를 한 번 확인하고, 문제가 있으면 `/health` 의 `translator.ready` 가 `false` 가 됩니다.
  첫 실행 때 PaddleOCR 모델을 내려받느라 수십 초 걸립니다.
- 같은 와이파이의 앱 개발 PC에서는 `http://<서버 PC IP>:8000` 으로 접속합니다.
- **시연 서버**는 발표용 Mac 노트북에서 `uv run python scripts/serve.py` 로 띄우고, Windows 앱 PC 가 같은 와이파이로 접속합니다. 설치부터 방화벽·인터넷 없는 시연까지 [`docs/deploy.md`](docs/deploy.md).
- **학교 서버**(Ubuntu, 2 vCPU)에는 systemd 서비스로 늘 켜 두고 main 머지 시 자동 갱신합니다. 외부 접속이라 `APP_TOKEN` 필수. [`docs/deploy-server.md`](docs/deploy-server.md) (#92).
- **자동 배포(CD):** 노트북에서 `uv run python scripts/deploy_watch.py` 를 켜 두면 main 에 머지되고 CI 가 통과한 뒤 약 1분 안에 서버가 새 코드로 다시 뜹니다. 시연 중에는 `.deploy-pause` 파일로 멈춥니다.
- **모니터링:** `.env` 에 `ENABLE_METRICS=true` 를 넣고 `docker compose -f monitoring/docker-compose.yml up -d` → http://localhost:3000 에서 대시보드를 봅니다 ([`docs/monitoring.md`](docs/monitoring.md)). Docker 는 모니터링에만 쓰고 서버는 그대로 직접 실행합니다.
- 시연 전에는 `uv run python scripts/demo_check.py --url http://<서버>:8000` 으로 체크리스트를 확인합니다 ([`docs/demo-rehearsal.md`](docs/demo-rehearsal.md)).

## 프로젝트 구조

```txt
app/
  api/v1/        엔드포인트
  services/ocr/  OCR 엔진 (PaddleOCR, Mock)
  services/translation/  번역기 (DeepL·OpenAI 어댑터, Mock) + 캐시
  services/frame.py      프레임 처리 (중복 화면 건너뛰기, 바뀐 문장 표시)
  services/session.py    세션별 직전 프레임 기록 (메모리, TTL)
  services/rate_limit.py 요청 제한 (IP 별 분당 횟수)
  services/screen.py     화면 번역 (OCR + 번역), REST·WS 공용
  services/stream.py     WebSocket 스트림 (최신 프레임만 처리)
  services/language.py   원본 언어 판별 (문자 체계)
  services/stt/          음성 인식 (Whisper, Mock) + 문장 구간 나누기
  services/audio_stream.py  WebSocket 음성 자막
  services/subtitles.py  자막 웹 주소용 자막 모음 (메모리) + SSE
  services/metrics.py    Prometheus 메트릭, api/metrics.py 가 /metrics 로 내보냄
  api/pages.py, pages/  자막 화면 /overlay/{sessionId}, 낭독 페이지 /read/{token}
  schemas/       요청·응답 형식
  core/          설정, 공통 오류
scripts/         시연 서버 실행(serve)·자동 배포(deploy_watch)·모델 미리 받기, 테스트 이미지 생성, OCR(합성·실제 스크린샷)·번역·음성 인식 벤치마크, 지연 측정, 시연 전 점검, 시연 노트북 OCR 점검(ocr_load_check), OpenAPI 생성, 검증
monitoring/      Prometheus·Grafana (Docker Compose, 대시보드)
pages/           GitHub Pages 용 Swagger 문서 페이지 (#102)
docs/            동작 원리(architecture), PoC 측정 결과, 사용법, 예전 제품 소개(product-brief, 참고용)
tests/           테스트
```

## 개발 방식

- 이슈 1개 = 브랜치 1개 = PR 1개. `main` 은 보호되어 **CI 통과** 후에만 머지됩니다 (승인은 필수 아님).
- PR 안의 커밋은 작업 단위별로 나누고(`feat:`, `test:`, `docs:` …), merge commit 으로 머지해 커밋을 그대로 남깁니다.
- 커밋 전 검증: `uv run python scripts/check.py` (포맷, 린트, 테스트). CI 도 PR 마다 같은 검사를 Ubuntu·Windows 에서 실행합니다.
- 코드 규칙과 작업 흐름은 [AGENTS.md](AGENTS.md) 에 정리되어 있으며, AI 코딩 에이전트(Claude Code 등)도 같은 규칙을 따릅니다.
  Claude Code 에서는 `/work-issue <이슈번호>` 로 이슈를 PR 까지 진행할 수 있고,
  `.claude/settings.json` 의 hook 이 자동 포맷, 종료 전 검증, main 직접 커밋·`.env` 수정 차단을 맡습니다.

## 팀

**Albino** — 아이디어 페스티벌 출품 프로젝트 · 백엔드 2명 + Flutter 앱 팀
