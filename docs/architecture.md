# 서버 동작 원리

알비노 서버가 화면 캡처를 받아 번역 결과를 돌려주기까지의 구조와 흐름을 한 곳에 정리한다 (#83).
세부 규격은 노션 API 명세서와 [`openapi.json`](openapi.json), 앱 연동 약속은 [`flutter-integration.md`](flutter-integration.md) 가 기준이다.

## 한 줄 요약

앱이 보낸 **화면 캡처**에서 영어 문장과 **위치(원본 화면 기준 좌표)**를 찾고(OCR), **한국어로 번역**해 함께 돌려준다.
앱은 그 위치에 투명 오버레이로 한국어를 덮어 그린다.

## 1. 전체 구성

```txt
┌──────────── Windows PC (사용자) ────────────┐        ┌──────────── Mac 노트북 (시연 서버) ────────────┐
│ Flutter 앱                                  │  같은   │ FastAPI 서버 :8000  (scripts/serve.py)          │
│  ├ 창·영역 선택, 화면 캡처 (C++ 네이티브)     │ 와이파이 │  ├ OCR: PaddleOCR PP-OCRv6_small (로컬, 무료)   │
│  ├ 캡처 → 서버 전송 ─────────────────────────┼───────▶│  ├ 번역: DeepL / OpenAI (클라우드, 키 필요)      │
│  └ 응답 좌표에 투명 오버레이로 한국어 그리기 ◀┼────────│  └ 상태는 모두 메모리 (DB 없음, 이미지 저장 안 함) │
└─────────────────────────────────────────────┘        │                                                 │
                                                       │ (선택) OBS 브라우저 소스 → /overlay/{sessionId} │
                                                       │ (선택) Docker: Prometheus + Grafana 대시보드    │
                                                       │ (선택) deploy_watch.py: main 머지 → 자동 갱신    │
                                                       └─────────────────────────────────────────────────┘
```

| 쪽 | 맡는 일 |
| --- | --- |
| 앱 (Flutter + Windows 네이티브) | 캡처 대상 선택, 캡처, 서버 전송, 좌표 → 화면 위치 변환(창 위치·DPI), 오버레이 표시, 입력 통과 |
| 서버 (이 저장소) | 이미지 검사, OCR, 문장 묶기, 좌표 복원, 번역, 캐시, 오류 처리. **원본 프레임 기준 픽셀 좌표**만 정확하게 돌려준다 |

- 시연 서버는 Mac(Apple Silicon)에서 로컬로 돌리고, 앱은 Windows PC 에서 같은 와이파이로 접속한다 (#36, #81, [`deploy.md`](deploy.md)).
- 서버와 앱이 같은 네트워크 안에서 직접 통신하므로 HTTPS·클라우드는 쓰지 않는다.
- 방송 직접 송출(#85)은 앱이 맡는다. 앱이 받은 번역 결과(문장, bbox)를 송출 영상에 합성하고 유튜브·치지직으로 RTMP 송출한다
  (Albino-client#43 ~ #48). 서버 쪽 변경은 없고, 스트림 키는 서버로 오지 않는다.
  송출 중에는 앱 PC 의 CPU·GPU 와 와이파이 업로드를 송출과 나눠 쓰므로 지연을 따로 잰다 (#86).

## 2. 프레임 하나의 처리 순서

`POST /api/v1/screen-translations` 기준. WS `/stream` 도 같은 함수(`services/screen.py` 의 `translate_screen`)를 쓴다.

```txt
앱: 캡처 → PNG/JPEG + frameId + sessionId 전송
 │
 ▼  ① 업로드 검사      5MB 초과 413, PNG·JPEG 아님 415, 열 수 없음 422          services/image.py
 ▼  ② 같은 화면인가?   이미지 해시가 직전 프레임과 같으면 OCR 생략(skipped)      services/frame.py
 ▼  ②' 어디가 바뀌었나? 직전 축소 이미지와 비교해 바뀐 영역만 읽고 나머지는 직전 문장  services/ocr/partial.py
 ▼  ③ 디코딩 + 축소    긴 변을 1280px 로 줄임 (OCR_MAX_SIDE)                    services/ocr/scaling.py
 ▼  ④ OCR             PaddleOCR 을 스레드에서 한 번에 하나만 실행, 10초 넘으면 504  services/ocr/gate.py
 ▼  ⑤ 문장 묶기        같은 줄의 단어 상자를 한 문장으로 (기울기 10° 넘게 다르면 따로)  services/ocr/grouping.py
 ▼  ⑥ 좌표 복원        줄인 이미지의 좌표를 원본 크기로 (원점 왼쪽 위, 픽셀)
 ▼  ⑦ 걸러내기         신뢰도 0.5 미만 제거 (OCR_MIN_CONFIDENCE), 문장마다 언어 판별  services/language.py
 ▼  ⑦' 줄 합치기       두 줄로 나뉜 자막·대화를 블록 하나로 (OCR_MERGE_LINES, #119)  services/ocr/paragraph.py
 ▼  ⑧ 새 문장 표시     직전 프레임에 없던 문장만 changed=true, 세션에 기록      services/session.py
 ▼  ⑨ 번역            캐시에 없는 문장만 묶어서 번역기에 한 번에              services/translation/service.py
 ▼  ⑩ 응답            문장마다 원문·번역문·bbox·changed·cached·error + timings
 │
앱: frameId 로 오래된 응답은 버리고, 최신 결과로 오버레이를 다시 그림
```

응답 예:

```json
{
  "frameId": "f-000123",
  "skipped": false,
  "imageWidth": 1280,
  "imageHeight": 720,
  "blocks": [
    {
      "id": "b1",
      "text": "Welcome, adventurer!",
      "translatedText": "환영합니다, 모험가님!",
      "confidence": 0.97,
      "bbox": { "x": 412, "y": 588, "width": 356, "height": 38 },
      "changed": true,
      "cached": false,
      "language": "en",
      "error": null
    }
  ],
  "timings": { "decodeMs": 8, "ocrMs": 290, "translateMs": 230, "totalMs": 540 }
}
```

- `skipped: true` 여도 `blocks` 는 비우지 않고 직전 문장을 `changed: false` 로 돌려준다. 앱은 응답 하나로 오버레이 전체를 다시 그릴 수 있다.
- `frameId`·`requestId` 는 요청 값을 그대로 돌려준다. 늦게 온 응답이 최신 화면을 덮지 않게 앱이 비교한다.
- 새로 나타난 문장(`changed: true`)은 같은 `sessionId` 의 방송 자막 페이지로도 보낸다.

### 보내는 방식 세 가지 (처리 내용은 같다)

| 방식 | 특징 | 언제 |
| --- | --- | --- |
| 통합 `POST /screen-translations` | 요청 하나로 OCR + 번역 | 가장 단순 |
| 분리 `POST /ocr` → `POST /translations` | 단계별로 따로. 앱이 `changed` 문장만 골라 번역 요청 가능 | 단계별 시간을 나눠 볼 때 |
| `WS /stream` | 연결을 유지한 채 프레임을 계속 보냄. 처리가 밀리면 **최신 프레임만** 처리 | 연속 캡처 |

기본 흐름은 Flutter 앱과 연결해 지연을 잰 뒤 정한다 (#8, #10).

## 3. 빠르게 만드는 장치

목표 지연(NFR-01): 캡처 → 번역 표시 **3초**, OCR 은 프레임당 **1초** 이하.

| 장치 | 효과 | 설정 |
| --- | --- | --- |
| 같은 화면이면 OCR 생략 (해시 비교) | 정지 화면이면 OCR 0ms | 세션(`sessionId`)이 있을 때 |
| 바뀐 영역만 다시 OCR | 1080p 60줄 화면에서 3줄만 바뀌면 2.6초 → 0.2초. 바뀐 넓이가 40% 를 넘으면 전체 OCR (#111) | `OCR_PARTIAL=true`, `OCR_PARTIAL_MAX_AREA=0.4`, 세션이 있을 때 |
| 인식 배치 1 | 글자 많은 화면 OCR 2배 이상 빠름 (#109) | `OCR_REC_BATCH_SIZE=1` |
| 긴 변 1280px 로 줄여서 인식 | 실제 1080p 스크린샷에서 원본 1.4초 → 0.7초, 메뉴 글자 정확도는 원본과 같음 (96%). 640 은 0.24초지만 메뉴 45% (#7) | `OCR_MAX_SIDE=1280` |
| 큰 화면 축소 하한 | 1440p·4K 의 작은 글자를 지킴 (대신 느려짐) | `OCR_MIN_SCALE` (기본 0 = 끔, #65) |
| 번역 캐시 (메모리 LRU) | 한 번 번역한 문장은 바로 | `TRANSLATION_CACHE_SIZE=5000` |
| 묶음 번역 | 여러 문장을 호출 한 번에 | |
| 숫자·기호만인 문장은 번역 안 함 | 게임 수치("34", "£972,336")는 원문 그대로. 실제 스크린샷 13장에서 151줄 중 34줄을 번역기로 보내지 않음, 표기도 안 바뀜 (#118) | 항상 |
| 최신 프레임만 처리 (WS) | 밀려도 지연이 쌓이지 않음 | |
| 무거운 일은 스레드에서 | OCR 중에도 다른 요청을 받음 | `run_in_threadpool` |

측정값은 [`ocr-poc.md`](ocr-poc.md), 왕복 지연은 [`flutter-integration.md`](flutter-integration.md) 참고.

## 4. 오류와 장애 처리

| 상황 | 서버 동작 |
| --- | --- |
| 번역기가 느리거나 장애 | 화면 번역은 **200 유지**. OCR 결과와 캐시 번역은 그대로, 못 한 문장만 `translatedText: null` + `error` (`TIMEOUT`·`PROVIDER_UNAVAILABLE`). 앱은 그 문장의 원문을 유지 (#64) |
| 번역 시간 제한 | 호출 1회 1초, 일시 오류면 1회 재시도, 요청 하나의 번역 전체 최대 1.5초 (`TRANSLATION_DEADLINE_SECONDS`) |
| 번역기 연결 유지 | DeepL 은 25~30초 쉬면 연결을 끊어 다음 번역이 새 연결(약 1.1초)로 1초 제한을 넘긴다. 서버가 켜져 있는 동안 항상 15초마다 사용량 조회(글자 수 안 씀)로 연결을 살려 둔다 (`TRANSLATOR_KEEPALIVE_SECONDS`, 0 이면 끔, #121, #123). 처음엔 최근 5분 안에 번역했을 때만 했는데, 5분 넘게 쉰 뒤 첫 번역이 빠져서 항상으로 바꿨다 |
| 한 문장 때문에 묶음 번역 실패 | 묶음을 반으로 나눠 다시 보내 실패한 문장만 골라냄 (ERR-03). 실패한 문장은 캐시하지 않음 |
| OCR 이 오래 걸림 | 10초 넘으면 504 `TIMEOUT` (`OCR_TIMEOUT_SECONDS`). 앱이 12초에 포기하므로 OCR + 번역 1.5초가 그 안에 들도록 정했다 (#106) |
| OCR 요청이 몰림 | OCR 은 **한 번에 하나만** 돈다 (`services/ocr/gate.py`). 다음 요청은 차례를 기다리고, 기다린 시간도 제한 시간에 들어간다. 차례를 못 받으면 504 `TIMEOUT` ("OCR busy"). 시간 초과로 응답을 먼저 돌려줘도 돌던 OCR 이 끝나야 다음 차례가 시작돼 작업이 쌓이지 않는다. 같은 화면(해시 일치)은 OCR 을 건너뛰어 기다리지 않는다 (#106) |
| 모델을 못 읽음 | 서버는 뜨고 `/health` 에 `ready: false`. 그 엔진을 쓰는 요청은 503 |
| 요청이 너무 많음 | IP 당 분당 120회 초과 시 429 `RATE_LIMITED` (`RATE_LIMIT_PER_MINUTE`, `/health` 제외. WS 는 연결 단위로 셈) |
| 너무 큰 요청 | 본문을 읽기 전에 `Content-Length` 로 413 (큰 업로드가 디스크 임시 파일로 넘어가지 않게) |

오류 응답은 모두 `{"error": {"code": "UPPER_SNAKE_CODE", "message": "..."}}` 이다. 코드 목록은 노션 API 명세서의 오류 표.

## 5. 엔진 구조

```txt
OcrEngine  (services/ocr/base.py)          Translator  (services/translation/base.py)
 ├ mock      고정 응답                       ├ mock      고정 응답
 ├ paddle    PaddleOCR (uv sync --group ocr) ├ deepl
 └ Unavailable  로드 실패 시                  ├ openai
                                             └ Unavailable  키 없음·로드 실패 시
```

- `create_ocr_engine` / `create_translator` 가 `.env` 설정으로 고른다. 라우터는 어떤 엔진인지 모른다.
- 모든 번역은 `translate_with_cache` 를 거친다 (캐시 → 묶음 호출 → 시간 제한·재시도 → 실패 문장 분리).
- 무거운 모델은 서버 시작 때 한 번만 읽는다 (`main.py` 의 lifespan). 실패해도 서버는 죽지 않는다.
- `MOCK_MODE=true` 면 OCR·번역이 항상 `"Welcome, adventurer!"` → `"환영합니다, 모험가님!"` 을 돌려준다. Flutter 팀의 연동 테스트용이라 **바꾸면 앱 팀에 알린다**.
- 번역 엔진은 DeepL 로 정했다 (#3, #10, 2026-12-24). 최종 OCR 엔진(PaddleOCR vs Windows 내장 OCR, #67)은 아직 정하지 않았다. 어느 쪽이든 인터페이스 뒤에 붙인다.

## 6. 서버가 기억하는 것

DB 는 쓰지 않는다. 아래는 모두 서버 메모리에 있고 재시작하면 사라진다 (#10, 2026-12-22).

| 무엇 | 용도 | 보관 | 위치 |
| --- | --- | --- | --- |
| 번역 캐시 | 같은 문장 재사용. 키 = 원문·언어·모드·용어집 | 최근 5000문장 | `services/cache.py` |
| 세션 | 직전 프레임 해시·문장(생략·`changed` 계산), 직전 프레임 축소 흑백 이미지(바뀐 영역 비교, 1080p 에서 약 230KB), 고유명사 번역 | 마지막 요청 후 10분 (`SESSION_TTL_SECONDS`), `DELETE /sessions/{id}` 로 즉시 삭제 | `services/session.py` |
| 요청 제한 기록 | IP 별 최근 1분 요청 시각 | 1분 | `services/rate_limit.py` |
| 자막 모음 | 방송 자막 페이지로 보낼 새 문장 | 세션과 같이 | `services/subtitles.py` |
| 메트릭 | 요청 수·처리 시간 (숫자만) | 서버 실행 동안 | `services/metrics.py` |

**이미지·오디오는 디스크·로그에 남기지 않는다 (NFR-06).** 메모리에서 처리하고 버린다. 자세한 내용은 [`privacy.md`](privacy.md).

## 7. 번역 품질 기능

| 기능 | 동작 | 기능 ID |
| --- | --- | --- |
| 문맥 | 직전 프레임에서 사라진 문장(앞 대사)을 함께 보내 참고 | TRN-04 |
| 분야별 말투 | `mode`: `general` · `game` · `education` | TRN-06 |
| 고유명사 일관성 | 같은 세션에서 한 번 정한 이름·지명 번역 유지 | TRN-07 |
| 사용자 용어집 | `/translations`, `/screen-translations` 의 `glossary` 우선 적용 | TRN-08 |
| 언어 자동 감지 | 문자 체계로 문장마다 언어 판별. `sourceLanguage=auto` 면 언어별로 묶어 번역하고 한국어는 그대로. 라틴 문자는 악센트 문자가 있는 문장이 2개 이상이면 원본 언어를 비워 DeepL 이 판별 (#131). 번역 언어가 일본어면 한국어 인식 모델로 읽어 한국어·영어 → 일본어 (#139, 기본 모델은 한글을 못 읽음) | OCR-06 |
| 기울어진·뒤집힌 글자 | 기운 상자(`polygon`)와 각도(`angle`)도 반환 | OCR-08 |

## 8. 주소 목록

| 주소 | 용도 | 기본 |
| --- | --- | --- |
| `GET /api/v1/health` | 서버·OCR·번역기 준비 상태 | 켜짐 |
| `POST /api/v1/ocr` | 글자·좌표만 | 켜짐 |
| `POST /api/v1/translations` | 문장 묶음 번역 | 켜짐 |
| `POST /api/v1/screen-translations` | OCR + 번역 한 번에 | 켜짐 |
| `WS /api/v1/stream` | 실시간 화면 번역 | 켜짐 |
| `DELETE /api/v1/sessions/{sessionId}` | 세션 정리 | 켜짐 |
| `/overlay/{sessionId}`, `GET /api/v1/subtitles/{sessionId}/events` | OBS 방송 자막 페이지와 SSE (확장 제안, [`overlay.md`](overlay.md)) | 켜짐, 이 PC 에서만 |
| `/metrics` | Prometheus 메트릭 ([`monitoring.md`](monitoring.md)) | 꺼짐 (`ENABLE_METRICS`) |
| `WS /api/v1/audio-stream` | 음성 자막 (범위 밖, 코드만 유지) | 꺼짐 (`ENABLE_AUDIO_STREAM`) |
| `/read/{token}` 등 | 낭독 페이지 (범위 밖, 코드만 유지, [`read-page.md`](read-page.md)) | 꺼짐 (`ENABLE_READ_PAGE`) |

`/api/v1` 은 문서 자동 생성(`/docs`)에 나온다. `/metrics` 와 HTML 페이지는 API 계약 밖이다.

## 9. 코드 지도

```txt
요청 ─▶ app/main.py            미들웨어: 큰 본문 거절, 요청 메트릭
     ─▶ app/api/v1/*.py        라우트 (얇게): 입력 받기 → 서비스 호출 → 응답
          │  의존성은 app/api/deps.py 의 *Dep 으로만 (전역 변수 없음)
          ▼
     app/services/screen.py    화면 번역 = frame.recognize_frame + translation.translate_with_cache
     app/services/frame.py     해시 비교 → 디코딩 → (바뀐 영역만) OCR → 신뢰도·changed
     app/services/ocr/         엔진 + 축소(scaling) + 문장 묶기(grouping) + 좌표(geometry)
     app/services/translation/ 엔진 + 캐시·제한 시간·재시도(service.py)
     app/services/stream.py    WS 메시지 처리 (start / frame / stop, 최신 프레임만)
```

## 10. 운영

| 항목 | 방법 | 문서 |
| --- | --- | --- |
| 시연 서버 실행 | `uv run python scripts/serve.py`. 시작 전 점검 + 앱 PC 에 넣을 주소 표시. macOS 에서 도는 동안 잠자기를 막고 배터리·IP 변경을 알린다 (#133) | [`deploy.md`](deploy.md) |
| 자동 배포 (CD) | `scripts/deploy_watch.py` 가 1분마다 main 확인 → CI 통과한 새 커밋이면 서버 중지 → 갱신 → 재시작 → `/health` 확인. 실패하면 이전 버전으로 되돌림. 시연 중에는 `.deploy-pause` | [`deploy.md`](deploy.md) |
| 모니터링 | `ENABLE_METRICS=true` + `docker compose -f monitoring/docker-compose.yml up -d` → Grafana 대시보드 | [`monitoring.md`](monitoring.md) |
| 시연 전 점검 | `scripts/demo_check.py --url http://<Mac IP>:8000` | [`demo-rehearsal.md`](demo-rehearsal.md) |
| 품질 관리 | PR 마다 CI 가 Ubuntu·Windows 에서 포맷·린트·테스트. main 은 보호, merge commit 으로 머지 | [`AGENTS.md`](../AGENTS.md) |

## 11. 정해지지 않은 것

| 항목 | 정하는 곳 |
| --- | --- |
| 번역 비용 모델과 월 비용 한도 (엔진은 DeepL 로 결정) | #10 |
| 기본 처리 흐름 (통합 / 분리 / WS), 캡처 주기, 시연 요청 제한 | #8, #10 |
| 최종 OCR 엔진, `OCR_MIN_SCALE` 기본값 | #7, #67, #10 |
