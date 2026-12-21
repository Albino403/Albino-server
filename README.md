# Albino Server

Flutter 앱이 보낸 화면 캡처에서 영어 문자와 좌표를 인식(OCR)하고 한국어로 번역해 돌려주는 백엔드.

- Python 3.11 + FastAPI
- OCR: PaddleOCR (PoC 예정) · 번역: DeepL 또는 OpenAI (PoC 후 선택)
- 현재는 **Mock 모드**로 고정 응답을 반환한다 (Flutter 선행 연동용)

## 실행

[uv](https://docs.astral.sh/uv/) 사용 (Python 3.11 자동 설치):

```bash
brew install uv          # Windows: winget install astral-sh.uv
uv sync                  # 가상환경(.venv) 생성 + 의존성 설치
cp .env.example .env     # 환경변수 (API 키는 여기에만)
uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

- API 문서: http://localhost:8000/docs
- 헬스체크: http://localhost:8000/api/v1/health
- 같은 와이파이의 Flutter 팀은 `http://<내 PC IP>:8000` 으로 접속

## 검증 (테스트 / 린트)

```bash
uv run python scripts/check.py        # format 검사 + lint + test (PR 전에 반드시 통과)
uv run python scripts/check.py --fix  # 자동 포맷·수정 후 검사
```

## 작업 방식 / AI 에이전트

- 이슈 1개 = 브랜치(`feat/<번호>-<작업>`) 1개 = PR 1개, `main` 은 PR 로만 머지
- 규칙은 [`AGENTS.md`](AGENTS.md) 가 기준 (Claude Code 는 `CLAUDE.md` 가 이를 불러옴)
- Claude Code 에서 `/work-issue <번호>` 로 이슈를 브랜치 → 구현 → 검증 → PR 까지 진행
- `.claude/settings.json` hooks: 수정한 파이썬 파일 자동 포맷, 종료 전 `scripts/check.py` 강제,
  main 직접 커밋·푸시 / force push / PR 머지 / `.env` 수정 차단

## 엔드포인트 (`/api/v1`)

| 메서드 | 경로 | 설명 | 상태 |
| --- | --- | --- | --- |
| GET | `/health` | 서버·OCR·번역기 상태 | 완료 |
| POST | `/ocr` | 이미지 → 문장·신뢰도·bbox | Mock |
| POST | `/translations` | 묶음 번역 + LRU 캐시 | Mock 번역기 |
| POST | `/screen-translations` | OCR + 번역 통합 | Mock |
| DELETE | `/sessions/{sessionId}` | 세션 종료 (204) | 스텁 |

오류는 `{"error": {"code": "...", "message": "..."}}` 형식으로 반환한다.

## 구조

```txt
app/
  main.py                 # 앱 생성, 라이프사이클(엔진·번역기·캐시 초기화)
  api/
    deps.py               # 의존성 주입
    v1/                   # 엔드포인트
  core/
    config.py             # .env 설정
    errors.py             # 공통 오류 규격
  services/
    image.py              # 업로드 이미지 검증·디코딩 (디스크 저장 없음)
    cache.py              # 번역 LRU 캐시
    ocr/                  # OcrEngine 인터페이스 + mock (paddle 추가 예정)
    translation/          # Translator 인터페이스 + mock (deepl/openai 추가 예정)
  schemas/                # 요청·응답 DTO (JSON은 camelCase)
tests/
  images/                 # OCR 테스트 이미지
```

## 다음 작업

- OCR PoC: `services/ocr/paddle.py` 에 `OcrEngine` 구현 후 `create_ocr_engine` 에 연결
- 번역 PoC: `services/translation/deepl.py`, `openai.py` 에 `Translator` 구현 후 `create_translator` 에 연결
- 중복 프레임 처리(`skipped` / `changed`), 세션 저장소, 요청 제한
