---
name: add-engine
description: 교체 가능한 엔진(OCR - PaddleOCR·Windows OCR, 번역 - DeepL·OpenAI)을 추가하거나 바꾼다. 실제 엔진·공급자를 연결하거나 PoC 할 때 사용. 음성 인식(Whisper)·TTS 는 지금 범위 밖이라 사용자에게 먼저 묻는다.
---

# 엔진 추가

엔진은 `app/services/<종류>/` 아래에 같은 패턴으로 둔다. 이 패턴을 그대로 따른다.

> 범위 (노션 `알비노`, 2026-12-22): 음성 인식·음성 번역·TTS 는 이번 범위 밖이다. `stt/` 는 선택 기능으로 코드만 유지한다.
> 이 종류의 엔진을 추가·변경하는 일은 사용자가 요청했을 때만 한다.

## 기존 종류

- `ocr/`: `OcrEngine` Protocol, `recognize(image) -> list[OcrLine]` (동기, threadpool 에서 실행).
  구현 예: `mock.py`, `paddle.py`
- `translation/`: `Translator` Protocol, `async translate(texts, source, target, mode) -> list[str]`.
  결과는 `texts` 와 같은 순서·같은 길이. 캐시는 `service.py` 의 `translate_with_cache` 가 맡는다.

새 종류(예: Whisper 용 `stt/`, `tts/`)도 같은 구조로 만든다:
`base.py`(결과 dataclass + `Protocol` + `Unavailable*`), `mock.py`, `__init__.py`의 `create_<종류>(settings)`.
그다음 `app/main.py` lifespan 에서 생성, `app/api/deps.py` 에 `<종류>Dep` 추가, `/health` 에 상태 항목 추가.

## 절차

1. 해당 종류의 `base.py`, `mock.py`, `__init__.py` 를 읽는다.
2. `app/services/<종류>/<엔진>.py` 에 클래스를 만든다: `name`(또는 `provider`), `ready` 프로퍼티, Protocol 메서드.
3. 무거운 모델은 요청마다가 아니라 `__init__` 에서 한 번만 로드한다. 무거운 라이브러리 import 도 `__init__` 안에서.
   로드 실패로 서버 시작이 죽으면 안 된다 → 팩토리에서 잡아 `Unavailable*` 를 반환하고 `/health` 에 `ready: false`.
4. 공급자 오류는 `AppError` 로 바꾼다 (503 `OCR_UNAVAILABLE` / `PROVIDER_UNAVAILABLE`, 504 `TIMEOUT`, 또는 새 UPPER_SNAKE 코드).
5. 설정은 `app/core/config.py` 와 `.env.example` 에 함께 추가한다 (키 값은 비워 둔다). 실제 키는 어디에도 쓰지 않는다.
6. 팩토리에서 설정값으로 분기한다. `MOCK_MODE=true` 면 여전히 mock 을 반환해야 한다.
7. 의존성:
   - 가벼운 SDK(deepl, openai 등): `uv add <패키지>`
   - 무거운 것(paddle, torch, whisper 모델 등): **먼저 사용자에게 묻고**, `uv add --group <이름> <패키지>` 로
     별도 의존성 그룹에 둔다. CI 는 기본 그룹만 설치한다.
8. 테스트: 공급자 클라이언트를 가짜로 바꿔 어댑터를 단위 테스트한다. 유료 API 호출·모델 다운로드 금지.
   무거운 그룹이 필요한 테스트 파일은 맨 위에서 `pytest.importorskip("<패키지>")` 를 **다른 import 보다 먼저** 한다
   (예: `tests/test_ocr_paddle.py`).
9. 상태가 바뀌면 README 의 기능 표를 고친다.

## 확인할 것

- 지연 예산은 끝에서 끝까지 1~3초. 측정한 호출당 시간을 PR 본문에 적는다.
  비교·측정이 필요하면 `scripts/` 에 벤치마크를 두고 결과를 `docs/<주제>-poc.md` 에 남긴다 (`docs/ocr-poc.md` 참고).
- 번역 엔진은 DeepL 로 정했다 (#10). OCR 엔진과 비용 모델은 미정이다. 사용자가 말하기 전에는 기본 공급자를 바꾸지 않는다.
