# Albino Server — 에이전트 작업 가이드

AI 코딩 에이전트(Claude Code, Codex, Cursor 등)와 사람이 함께 따르는 규칙. 이 파일이 기준이다.

## 프로젝트

**알비노** — 게임·영상 속 외국어를 인식해 원래 위치에 한국어를 덮어씌우는 Flutter 데스크톱 앱의 백엔드.
앱이 보낸 화면 캡처에서 **영어 문자와 좌표를 인식(OCR)**하고 **한국어로 번역**해, 원본 프레임 기준 좌표와 함께 돌려준다.
백엔드 2명.

- 기획·명세: 노션 `알비노` (제품 방향·범위의 기준), `알비노 / 백엔드`, `API 명세서`
  (기능 ID: CAP-xx, OCR-xx, TRN-xx, OVL-xx, ERR-xx, NFR-xx). **기능 작업 전에 노션 `알비노` 페이지를 확인한다.**
- 구성: Flutter 데스크톱 UI + Windows 네이티브 캡처·오버레이(C++) + 이 서버(Python/FastAPI)
- 작업 단위: GitHub 이슈. 라벨 `P0`(MVP 필수) > `P1` > `P2`
- 목표 지연: 캡처 → 번역 표시 3초 이내 (NFR-01), OCR 프레임당 1초 이하

## 범위 (노션 `알비노`, 2026-12-22 + 방송 송출 #85, 2026-12-23)

> 방송 송출은 아직 노션에 없다. 노션을 고치기 전까지는 #85 가 기준이다.

- **우선:** 개인 화면 번역. 실제 캡처 → OCR → 번역 → 오버레이 연동과 검증 (영어·일본어·중국어·라틴 문자 언어 → 한국어, 한국어·영어 → 일본어, #131 #137 #139. 창 모드·테두리 없는 창)
- **방송 송출 (2026-12-23 추가, #85):** 앱이 유튜브·치지직으로 직접 RTMP 송출하고, 송출 영상에 번역 자막을 합성한다.
  - 구현은 Albino-client (Albino403/Albino-client#43 ~ #48). 서버는 지금 API(문장, bbox)를 그대로 돌려주고 새 엔드포인트는 없다.
  - 플랫폼 API·OAuth 는 쓰지 않는다. 송출 주소와 스트림 키만 쓴다.
  - **스트림 키는 서버로 보내지 않고, 서버 코드·로그·설정에서 다루지 않는다.**
  - 송출 중 지연 확인은 #86. 앱 PC 에서 게임·인코딩이 함께 돌고, 와이파이 업로드를 송출과 나눠 쓴다.
- **확장 제안:** OBS 방송 자막 — 로컬 자막 주소(`/overlay/{sessionId}`, #51). 직접 송출 대신 OBS 를 쓸 때의 대안으로 유지한다
- **이번 범위 밖:** 음성 인식·음성 번역·TTS·학습 모드, 외부 시청자용 웹페이지(별도 서버·접근 제어 필요, 추후 검토)
  - 이미 만든 음성 자막(`/audio-stream`, #15)과 낭독 페이지(`/read/{token}`, #52)는 **선택 기능으로 코드만 유지**한다.
    고치거나 늘리는 작업은 사용자가 요청할 때만 한다. 기본은 꺼짐이고 `ENABLE_AUDIO_STREAM`, `ENABLE_READ_PAGE` 로 켠다 (#66).
- `docs/product-brief.md` 는 예전 방향(Windows 독립 앱 + Whisper + TTS)의 참고 자료다. 기준으로 쓰지 않는다.

## 결정 사항 (바꾸려면 사용자에게 묻는다)

- 제품 방향: Flutter 앱 + FastAPI 서버 (노션 `알비노`, 2026-12-22)
- 방송: 앱이 유튜브·치지직으로 직접 송출, 서버 API 변경 없음, 스트림 키는 앱에서만 다룬다 (#85, 2026-12-23)
- 시연 서버: 발표용 Mac 노트북(Apple Silicon)에서 로컬 실행, 앱(Windows PC)은 같은 와이파이로 접속 (#36, #81, `docs/deploy.md`)
- 학교 서버 배포: Ubuntu 22.04, 2 vCPU x86, 4 GB. systemd 서비스(`deploy/albino-server.service`)로 늘 켜 두고, 외부 접속이라 `APP_TOKEN` 을 설정한다 (#91, #92, `docs/deploy-server.md`)
- DB 를 쓰지 않는다. 서버 상태는 모두 메모리, 재시작하면 사라져도 된다 (#10 댓글, 2026-12-22)
- Docker 는 모니터링(Prometheus·Grafana, `monitoring/`)에만 쓴다. 서버는 Docker 없이 직접 실행 (#79, 2026-12-23)
- 이미지·오디오는 저장하지 않는다 (NFR-06)
- OCR: PaddleOCR PP-OCRv6_small, 긴 변 1280px 로 축소해서 인식 (`OCR_MAX_SIDE=1280`, #7, 2026-12-26. 처음엔 640, #57)
- 번역 엔진: DeepL (`TRANSLATOR_PROVIDER=deepl`, #3, #10, 2026-12-24). OpenAI 어댑터는 인터페이스 뒤에 그대로 둔다
- 원본 언어: 지금 OCR 모델(PP-OCRv6_small)이 읽는 언어(영어·일본어·중국어·라틴 문자 언어)를 모두 번역한다.
  러시아어·아랍어·태국어 등 다른 OCR 모델이 필요한 언어는 아직 하지 않는다 (OCR 시간이 몇 배, #131, 2026-12-28)
- 번역 언어: 한국어, 일본어 (일본 관람객 시연, #137, 2026-12-29). 번역 언어가 일본어면 한국어 인식 모델
  (`korean_PP-OCRv5_mobile_rec`, `OCR_KOREAN_REC_MODEL`)로 읽는다. 기본 모델은 한글을, 한국어 모델은 일본어를 못 읽는다 (#139)
- 번역 `mode` 기본값: `general` 유지. 앱이 사용자가 고른 분야(일반·게임·교육)를 `mode` 로 보낸다 (#117, 2026-12-27).
  game 은 게임 UI 단어를 고치지만(OK → 확인, Orders → 명령) 나빠지는 단어도 있다(Report → 신고)

## 미정 사항 (혼자 결정하지 말 것)

아래는 팀에서 정하지 않았다. 필요하면 사용자에게 묻고, 아니면 `TODO` 로 남기고 PR 에 적는다 (#10).

- 번역 비용 모델 (무료 / 구독 / 사용자 API 키)과 월 비용 한도, 최종 OCR 엔진 (PaddleOCR vs Windows 내장 OCR)
  → 엔진은 반드시 인터페이스 뒤에 두어 어느 쪽이든 붙일 수 있게 한다.
- 첫 지원 게임 목록, 기본 처리 흐름 (통합 `/screen-translations` vs 분리 `/ocr` → `/translations`, #8)

## 명령어

```bash
uv sync                                   # 의존성 (PaddleOCR: --group ocr, Whisper: --group stt 선택 기능)
uv run python scripts/check.py            # ★ 검증: format + lint + test. 끝내기 전에 반드시 통과
uv run python scripts/check.py --fix      # 포맷·자동 수정 후 검증
uv run pytest tests/test_api.py -q        # 일부 테스트만
uv run uvicorn app.main:app --reload      # 서버 (http://localhost:8000/docs)
uv run python scripts/serve.py            # 시연 서버 (점검 + 앱 PC 주소, docs/deploy.md)
uv run python scripts/deploy_watch.py     # 시연 노트북 자동 배포: main 머지 + CI 통과 시 서버 갱신 (#76)
docker compose -f monitoring/docker-compose.yml up -d  # 모니터링 (ENABLE_METRICS=true 필요, docs/monitoring.md)
```

## 구조

```txt
app/
  main.py               앱 생성, lifespan 에서 OCR 엔진·음성 인식·번역기·캐시·세션 저장소·자막 모음을 app.state 에 생성
  api/deps.py           의존성 주입 (SettingsDep, OcrDep, SttDep, TranslatorDep, CacheDep, SessionDep, SubtitleDep)
  api/websocket.py      WS 라우트 공용 흐름 serve_websocket (accept → 연결 단위 요청 제한 → 처리 → 닫기)
  api/v1/*.py           엔드포인트 (prefix /api/v1)
  core/config.py        설정 (.env → Settings)
  core/errors.py        AppError + 공통 오류 응답
  schemas/              요청·응답 DTO
  services/ocr/         OcrEngine 인터페이스 + 구현 (mock, paddleocr)
  services/translation/ Translator 인터페이스 + 구현 (mock, deepl_translator, openai_translator)
                        모든 번역은 service.py 의 translate_with_cache 를 거친다 (캐시·제한 시간·재시도)
  services/cache.py     번역 LRU 캐시
  services/frame.py     프레임 처리: 해시 비교로 OCR 생략, 직전 문장과 비교해 changed 계산
  services/session.py   세션 저장소 (sessionId → 직전 프레임 해시·문장, TTL 만료)
  services/image.py     업로드 검사·해시·디코딩 (이미지는 메모리에서만 다룬다)
  services/rate_limit.py 요청 제한 (/health 를 뺀 라우터에 dependencies 로 적용)
  services/screen.py    화면 번역 translate_screen (REST /screen-translations, WS /stream 공용)
  services/stream.py    WS /stream 메시지 처리 (start/frame/stop, 최신 프레임만 처리)
  services/language.py  원본 언어 판별 detect_language (문자 체계 기반, OCR-06)
  services/stt/         SpeechRecognizer 인터페이스 + 구현 (mock, whisper) + segmenter.py (말·무음 구간)
  services/audio_stream.py WS /audio-stream 처리 (partial 은 최신만, final 은 순서대로 번역)
  services/metrics.py   Prometheus 메트릭 (앱마다 레지스트리, 숫자만). api/metrics.py 가 /metrics 로 내보냄 (#79)
  services/subtitles.py SubtitleHub (세션별 새 자막 → 자막·낭독 페이지, 읽기 토큰, 메모리) + SSE 본문
  api/pages.py          /overlay/{sessionId} 자막 화면, /read/{token} 낭독 페이지 (/api/v1 밖, HTML 은 app/pages/)
scripts/                검증(check.py), 측정 스크립트
tests/                  pytest (TestClient, conftest.py 의 client / png_bytes 픽스처, 오디오 도우미 tests/audio.py)
monitoring/             Prometheus·Grafana Docker Compose + 대시보드 JSON (#79)
docs/                   동작 원리(architecture.md), 제품 소개, PoC 결과 등 측정 기록
.claude/                Claude Code 하네스 (hooks, skills, 팀 공용 settings.json)
```

## 코드 규칙

- **API 계약은 노션 API 명세서가 기준.** 필드를 추가·변경하면 PR 본문에 적고 Flutter 팀에 알린다.
- DTO 는 `schemas/common.py` 의 `CamelModel` 을 상속한다. 파이썬은 snake_case, JSON 은 camelCase.
- 오류는 `raise AppError(status, "UPPER_SNAKE_CODE", "message")`. 응답은 `{"error": {"code", "message"}}`.
  코드 이름은 API 명세서의 오류 표를 따른다 (예: `PAYLOAD_TOO_LARGE`, `PROVIDER_UNAVAILABLE`).
- 외부 서비스(OCR, 번역)는 반드시 인터페이스(`OcrEngine`, `Translator`) 뒤에 두고
  `create_ocr_engine` / `create_translator` 에서 설정으로 고른다. 라우터에서 SDK 를 직접 부르지 않는다.
- 엔진·캐시·설정은 `api/deps.py` 의 `*Dep` 으로만 받는다. 전역 변수 금지. 로직은 `services/`, 라우트는 얇게.
- 새 구현을 추가해도 mock 은 계속 동작해야 한다 (`MOCK_MODE=true` 로 Flutter 팀이 연동 테스트 중).
- **Mock 응답은 앱 팀과의 계약이다.** mock 출력을 바꾸면 테스트를 고치고 PR·보고에 반드시 적는다.
- 무거운 모델은 요청마다가 아니라 엔진 생성 시 한 번만 로드한다. 로드에 실패해도 서버 시작이 죽으면 안 된다
  (`Unavailable*` 엔진 + `/health` 의 `ready: false`).
- OCR bbox 는 **원본 프레임 기준 픽셀, 원점 왼쪽 위**. 축소해서 처리했다면 원래 크기로 되돌린다.
- `frameId`, `requestId` 는 요청 값을 그대로 응답에 넣는다.
- 무거운 동기 작업(OCR·로컬 모델 추론)은 `run_in_threadpool` 로 감싼다. 번역기 호출은 `async`.
- 새 설정은 `core/config.py` 와 `.env.example` 에 함께 추가하고 주석을 단다.
- 미완성 부분의 TODO 에는 기능 ID 를 남긴다 (예: `TODO(OCR-04)`, `TODO(NFR-07)`).
- 자막·낭독용 출력은 순수 텍스트로. 화면낭독기가 읽어 버릴 장식 문자나 HTML 을 넣지 않는다.
- 커밋 메시지, 주석, 문서는 한국어로 쓴다 (파일이 이미 영어면 그대로). 커밋 형식은 "커밋 규칙" 참고.

## 작업별 절차 (Claude Code 스킬)

- 이슈 하나를 PR 까지: `/work-issue <번호>` (`.claude/skills/work-issue`)
- 엔진 추가·교체 (OCR, 번역. 음성 인식·TTS 는 범위 밖이라 먼저 묻는다): `.claude/skills/add-engine`
- 엔드포인트 추가·응답 형식 변경: `.claude/skills/add-endpoint`

다른 에이전트도 같은 절차를 따르려면 위 `SKILL.md` 파일을 읽으면 된다.

## 절대 하지 말 것

- 업로드 이미지·오디오를 디스크·DB·로그에 저장 (NFR-06). 메모리에서만 처리하고 버린다.
- API 키를 코드·테스트·커밋·로그에 넣기. 키는 `.env` 에만 둔다 (`.env` 는 읽지도 수정하지도 않는다).
- 방송 스트림 키를 서버 요청·설정·로그로 받거나 남기기. 스트림 키는 앱에서만 다룬다 (#85).
- 테스트에서 실제 외부 API(DeepL, OpenAI) 호출. 가짜 구현이나 monkeypatch 를 쓴다.
- 무거운 의존성(paddleocr 등)을 기본 의존성에 추가. `[dependency-groups]` 에 따로 두고,
  그 의존성이 필요한 테스트는 `pytest.importorskip` 으로 건너뛰게 한다.
- `main` 에 직접 커밋·푸시, PR 머지, force push. (머지는 팀원 리뷰 후 사람이 한다)

## 작업 흐름 (이슈 1개 = 브랜치 1개 = PR 1개)

1. `gh issue view <번호>` 로 이슈와 체크리스트를 읽는다. 관련 노션 기능 ID 를 확인한다.
2. 최신 main 에서 브랜치를 만든다: `feat/<번호>-<짧은-영문-설명>` (버그 `fix/`, 문서 `docs/`)
3. 구현 + 테스트. 새 동작에는 테스트를 추가한다 (정상 1개 이상 + 오류 케이스).
   **작업 단위가 하나 끝날 때마다 커밋한다** (아래 "커밋 규칙").
4. `uv run python scripts/check.py` 통과.
5. 커밋을 정리해 push 한다. PR 하나에 커밋 하나로 몰지 않는다.
6. push 후 PR: 제목은 이슈 제목, 본문 첫 줄 `Closes #번호`, 이슈 라벨을 그대로 붙인다.
   본문에는 요약, 변경 사항, 확인 방법, 남은 일·리뷰 포인트를 적는다.
7. 이슈 범위 밖의 문제를 발견하면 고치지 말고 PR 본문 "남은 일"에 적는다.
8. PR 을 올린 뒤 `gh pr checks <PR번호> --watch` 로 CI 결과를 확인하고, 실패하면 고쳐서 다시 push 한다.

`main` 은 GitHub 에서 보호되어 있다: PR 로만 머지, CI(`check (ubuntu-latest)`,
`check (windows-latest)`) 통과, 리뷰 대화 해결 필수, force push·삭제 금지.

## 커밋 규칙

- **PR 하나에 작업 단위별로 여러 커밋.** 의존성·설정, 핵심 구현, 테스트, 문서처럼 하나의 목적마다 커밋을 나눈다.
  한 커밋은 리뷰어가 "이 커밋은 무엇을 했다" 를 한 문장으로 말할 수 있는 크기로.
- 각 커밋은 그 시점에 깨지지 않게 한다 (테스트를 고치는 커밋을 구현 커밋보다 늦게 두지 않는다).
- 형식: `<타입>: <무엇을 했는지> (#이슈번호)` + 필요하면 본문에 이유·세부 사항 (한국어).
  타입은 `feat`(기능), `fix`(버그), `test`, `docs`, `refactor`, `chore`(설정·의존성), `ci`.
- 예시 (번역기 추가 PR):
  ```txt
  chore: deepl, openai SDK 의존성 추가 (#3)
  feat: DeepL 번역기 어댑터 (#3)
  feat: OpenAI 번역기 어댑터 (#3)
  test: 번역기 어댑터 가짜 클라이언트 테스트 (#3)
  feat: 번역 비교 벤치마크 스크립트와 테스트 문장 (#3)
  docs: 번역 PoC 문서와 README 구조 갱신 (#3)
  ```
- 머지는 **merge commit** 으로 해서 PR 의 커밋을 main 에 그대로 남긴다 (squash 하지 않는다).
  머지 커밋 제목: `Merge: <PR 제목> (#PR번호)`.

## 측정·PoC 작업

- 결과는 `docs/<주제>-poc.md` 에 표로 남긴다: 환경(OS, CPU/GPU), 버전, 측정 방법, 수치, 결론.
- 재현 가능한 스크립트를 `scripts/` 에 둔다.
