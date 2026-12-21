# Albino Server

Flutter 앱이 보낸 화면 캡처에서 영어 문자와 좌표를 인식(OCR)하고 한국어로 번역해 돌려주는 백엔드.

- Python 3.11 + FastAPI
- OCR: PaddleOCR (PP-OCRv6 small, CPU 프레임당 약 0.6초 — [PoC 결과](docs/ocr-poc.md))
- 번역: DeepL 또는 OpenAI (PoC 후 선택, 현재는 Mock 번역기)
- 기본은 **Mock 모드**로 고정 응답을 반환한다 (Flutter 선행 연동용)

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
- 실제 OCR 사용: `uv sync --group ocr` 후 `.env` 에서 `MOCK_MODE=false`
  (첫 실행 때 PaddleOCR 모델을 내려받아 수십 초 걸림)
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

## 브랜치 규칙

- `main` 은 보호되어 있다: **PR 로만 머지**, CI(`check (ubuntu-latest)`, `check (windows-latest)`) 통과 필수,
  리뷰 대화 해결 필수, force push·삭제 금지. 승인(approve)은 필수가 아니다.
- CI(`.github/workflows/ci.yml`)는 PR 과 main push 마다 ruff format 검사, ruff lint, pytest 를 실행한다.

## 엔드포인트 (`/api/v1`)

| 메서드 | 경로 | 설명 | 상태 |
| --- | --- | --- | --- |
| GET | `/health` | 서버·OCR·번역기 상태 | 완료 |
| POST | `/ocr` | 이미지 → 문장·신뢰도·bbox | PaddleOCR / Mock |
| POST | `/translations` | 묶음 번역 + LRU 캐시 | Mock 번역기 |
| POST | `/screen-translations` | OCR + 번역 통합 | PaddleOCR + Mock 번역기 |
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
    ocr/                  # OcrEngine 인터페이스, paddle, mock, 문장 묶기(grouping)
    translation/          # Translator 인터페이스 + mock (deepl/openai 추가 예정)
  schemas/                # 요청·응답 DTO (JSON은 camelCase)
scripts/
  make_test_images.py     # OCR 합성 테스트 이미지 + 정답 생성
  ocr_benchmark.py        # 모델·입력 크기별 정확도/속도 비교
docs/
  ocr-poc.md              # OCR PoC 결과
tests/
  images/                 # OCR 테스트 이미지 + ground_truth.json
```

## 다음 작업

- 실제 게임·영상 스크린샷으로 OCR 재측정, Windows PC 측정
- 번역 PoC: `services/translation/deepl.py`, `openai.py` 에 `Translator` 구현 후 `create_translator` 에 연결
- 중복 프레임 처리(`skipped` / `changed`), 세션 저장소, 요청 제한
