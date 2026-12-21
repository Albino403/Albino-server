# Albino Server — 에이전트 작업 가이드

AI 코딩 에이전트(Claude Code, Codex, Cursor 등)와 사람이 함께 따르는 규칙. 이 파일이 기준이다.

## 프로젝트

Flutter 데스크톱 앱이 보낸 화면 캡처에서 **영어 문자와 좌표를 인식(OCR)**하고 **한국어로 번역**해,
원본 프레임 기준 좌표와 함께 돌려주는 백엔드. 아이디어 페스티벌 출품작, 백엔드 2명.

- 기획·명세: 노션 `아이디어 페스티벌 / 백엔드`, `API 명세서` (기능 ID: OCR-xx, TRN-xx, ERR-xx, NFR-xx)
- 작업 단위: GitHub 이슈. 라벨 `P0`(MVP 필수) > `P1` > `P2`
- 목표 지연: 캡처 → 번역 표시 3초 이내 (NFR-01), OCR 프레임당 1초 이하

## 명령어

```bash
uv sync                                   # 의존성 (PaddleOCR 포함: uv sync --group ocr)
uv run python scripts/check.py            # ★ 검증: format + lint + test. 끝내기 전에 반드시 통과
uv run python scripts/check.py --fix      # 포맷·자동 수정 후 검증
uv run pytest tests/test_api.py -q        # 일부 테스트만
uv run uvicorn app.main:app --reload      # 서버 (http://localhost:8000/docs)
```

## 구조

```txt
app/
  main.py               앱 생성, lifespan 에서 OCR 엔진·번역기·캐시를 app.state 에 생성
  api/deps.py           의존성 주입 (SettingsDep, OcrDep, TranslatorDep, CacheDep)
  api/v1/*.py           엔드포인트 (prefix /api/v1)
  core/config.py        설정 (.env → Settings)
  core/errors.py        AppError + 공통 오류 응답
  schemas/              요청·응답 DTO
  services/ocr/         OcrEngine 인터페이스 + 구현 (mock, paddleocr)
  services/translation/ Translator 인터페이스 + 구현 (mock, deepl/openai 예정)
  services/cache.py     번역 LRU 캐시
scripts/                검증(check.py), 측정 스크립트
tests/                  pytest (TestClient, conftest.py 의 client / png_bytes 픽스처)
docs/                   PoC 결과 등 측정 기록
.claude/                Claude Code 하네스 (hooks, skills, 팀 공용 settings.json)
```

## 코드 규칙

- **API 계약은 노션 API 명세서가 기준.** 필드를 추가·변경하면 PR 본문에 적고 Flutter 팀에 알린다.
- DTO 는 `schemas/common.py` 의 `CamelModel` 을 상속한다. 파이썬은 snake_case, JSON 은 camelCase.
- 오류는 `raise AppError(status, "UPPER_SNAKE_CODE", "message")`. 응답은 `{"error": {"code", "message"}}`.
  코드 이름은 API 명세서의 오류 표를 따른다 (예: `PAYLOAD_TOO_LARGE`, `PROVIDER_UNAVAILABLE`).
- 외부 서비스(OCR, 번역)는 반드시 인터페이스(`OcrEngine`, `Translator`) 뒤에 두고
  `create_ocr_engine` / `create_translator` 에서 설정으로 고른다. 라우터에서 SDK 를 직접 부르지 않는다.
- 새 구현을 추가해도 mock 은 계속 동작해야 한다 (`MOCK_MODE=true` 로 Flutter 팀이 연동 테스트 중).
- OCR bbox 는 **원본 프레임 기준 픽셀, 원점 왼쪽 위**. 축소해서 처리했다면 원래 크기로 되돌린다.
- `frameId`, `requestId` 는 요청 값을 그대로 응답에 넣는다.
- 무거운 동기 작업(OCR 추론)은 `run_in_threadpool` 로 감싼다.
- 새 설정은 `core/config.py` 와 `.env.example` 에 함께 추가하고 주석을 단다.

## 절대 하지 말 것

- 업로드 이미지를 디스크·DB·로그에 저장 (NFR-06). 메모리에서만 처리하고 버린다.
- API 키를 코드·테스트·커밋·로그에 넣기. 키는 `.env` 에만 둔다 (`.env` 는 읽지도 수정하지도 않는다).
- 테스트에서 실제 외부 API(DeepL, OpenAI) 호출. 가짜 구현이나 monkeypatch 를 쓴다.
- 무거운 의존성(paddleocr 등)을 기본 의존성에 추가. `[dependency-groups]` 에 따로 두고,
  그 의존성이 필요한 테스트는 `pytest.importorskip` 으로 건너뛰게 한다.
- `main` 에 직접 커밋·푸시, PR 머지, force push. (머지는 팀원 리뷰 후 사람이 한다)

## 작업 흐름 (이슈 1개 = 브랜치 1개 = PR 1개)

1. `gh issue view <번호>` 로 이슈와 체크리스트를 읽는다. 관련 노션 기능 ID 를 확인한다.
2. 최신 main 에서 브랜치를 만든다: `feat/<번호>-<짧은-영문-설명>` (버그 `fix/`, 문서 `docs/`)
3. 구현 + 테스트. 새 동작에는 테스트를 추가한다 (정상 1개 이상 + 오류 케이스).
4. `uv run python scripts/check.py` 통과.
5. 커밋 메시지: `<이슈 제목 요약> (#번호)` + 본문에 변경 요약 (한국어).
6. push 후 PR: 제목은 이슈 제목, 본문 첫 줄 `Closes #번호`, 이슈 라벨을 그대로 붙인다.
   본문에는 요약, 변경 사항, 확인 방법, 남은 일·리뷰 포인트를 적는다.
7. 이슈 범위 밖의 문제를 발견하면 고치지 말고 PR 본문 "남은 일"에 적는다.
8. PR 을 올린 뒤 `gh pr checks <PR번호> --watch` 로 CI 결과를 확인하고, 실패하면 고쳐서 다시 push 한다.

`main` 은 GitHub 에서 보호되어 있다: PR 로만 머지, 승인 1명, CI(`check (ubuntu-latest)`,
`check (windows-latest)`) 통과, 리뷰 대화 해결 필수, force push·삭제 금지.

## 측정·PoC 작업

- 결과는 `docs/<주제>-poc.md` 에 표로 남긴다: 환경(OS, CPU/GPU), 버전, 측정 방법, 수치, 결론.
- 재현 가능한 스크립트를 `scripts/` 에 둔다.
