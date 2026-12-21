# Albino Server

Backend for a game-streaming translation and accessibility helper. Full product brief: `docs/product-brief.md`. Read it before any feature work.

## Product in short

- Streamer plays an English game. The app turns on-screen text (OCR) and game voice (speech recognition) into Korean subtitles in near real time.
- Output is only web URLs: a subtitle overlay URL that the streamer adds as a browser source (OBS, PRISM, Streamlabs, XSplit), and a viewer read-aloud page for blind viewers (screen reader / TTS).
- Goal: "one install, one URL". Simple setup beats feature count.
- No hooking into game processes. Screen capture only (anti-cheat safety).
- Target latency: subtitles 1–3 s behind. Keep the hot path cheap: cache, skip unchanged frames, batch translation.

MVP scope (do not build past this without asking):
1. OCR on a chosen screen region, then translate, then show in the subtitle URL.
2. Game voice, then speech recognition, then translate, then the same subtitle URL.
3. Viewer read-aloud page that works with screen readers.

Later, not MVP: TTS mixed into stream audio, shared per-game glossaries, tone setting (존댓말/반말), viewer browser extension.

Open decisions (do not decide silently; ask or leave a TODO): app name, first supported games, translation engine and cost model (free / subscription / user API key), local vs cloud models, OCR engine.

Known mismatch: `README.md` says a Flutter app sends captures and lists PaddleOCR + DeepL/OpenAI. The brief lists Windows OCR + Whisper and a local web server. Both are candidates. Keep engines behind interfaces so either works.

## Stack and commands

Python 3.11, FastAPI, pydantic-settings, Pillow. Package manager: `uv`.

```bash
uv sync
uv run uvicorn app.main:app --reload --port 8000
uv run pytest -q
uv run ruff check . && uv run ruff format --check .
```

Done means: `pytest` passes, `ruff check` and `ruff format --check` are clean.

## Code map

- `app/main.py`: app factory, lifespan creates OCR engine, translator, cache on `app.state`.
- `app/api/deps.py`: DI. Endpoints get engines only through `OcrDep`, `TranslatorDep`, `CacheDep`, `SettingsDep`.
- `app/api/v1/*.py`: one router per resource, registered in `app/api/v1/router.py`.
- `app/services/ocr/`, `app/services/translation/`: `Protocol` interface in `base.py`, `mock.py`, `Unavailable*` fallback, factory in `__init__.py`.
- `app/services/translation/service.py`: `translate_with_cache`. All translation goes through it.
- `app/schemas/`: DTOs. All extend `CamelModel`.
- `app/core/errors.py`: `AppError` and the error envelope.

## Rules

- JSON is camelCase, Python is snake_case. New DTOs extend `CamelModel`. Form fields use `alias="camelCase"`.
- Errors: raise `AppError(status, "UPPER_SNAKE_CODE", "message")`. Never return error dicts by hand. Response shape stays `{"error": {"code", "message"}}`.
- New engine (OCR, translator, speech recognition, TTS): implement the `Protocol`, add it to the factory, keep `MOCK_MODE=true` working. Use the `add-engine` skill.
- Blocking or CPU-heavy calls (OCR, local models) run via `run_in_threadpool`. Translator calls are `async`.
- Uploaded images stay in memory. Never write captures or audio to disk (NFR-06).
- API keys come only from `.env` through `Settings`. Never hardcode or log keys. Never read or print `.env`.
- Mock responses are a contract for the client team. Do not change mock output without updating tests and telling the user.
- Every endpoint change needs a test in `tests/`. Tests use the `client` fixture with mock mode.
- Keep IDs from the spec in TODOs (e.g. `TODO(OCR-04)`, `NFR-07`).
- Accessibility output (read-aloud page, subtitle text) must stay plain text with no decoration a screen reader would read out.

## Communication

The team writes in Korean. Write commit messages, comments and docs in Korean unless the file already uses English.
