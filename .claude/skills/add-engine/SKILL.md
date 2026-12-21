---
name: add-engine
description: Add or swap a pluggable engine in Albino Server (OCR such as PaddleOCR or Windows OCR, translator such as DeepL or OpenAI, speech recognition such as Whisper, or TTS). Use when the user asks to connect, implement, or PoC a real engine or provider.
---

# Add an engine

Engines live in `app/services/<kind>/` and follow one pattern. Copy it exactly.

## Existing kinds

- `ocr/`: `OcrEngine` protocol, `recognize(image) -> list[OcrLine]` (sync, runs in threadpool).
- `translation/`: `Translator` protocol, `async translate(texts, source, target, mode) -> list[str]`, same order and length as `texts`.

A new kind (for example `stt/` for Whisper, `tts/`) gets the same layout: `base.py` (dataclass result + `Protocol` + `Unavailable*`), `mock.py`, `__init__.py` with `create_<kind>(settings)`, then wire it in `app/main.py` lifespan and add a `<Kind>Dep` in `app/api/deps.py`, plus a status entry in `/health`.

## Steps

1. Read `base.py`, `mock.py`, `__init__.py` of the kind.
2. Create `app/services/<kind>/<engine>.py` with a class that has `name` or `provider`, a `ready` property and the protocol method.
3. Load heavy models once in `__init__`, not per call. If loading fails, `ready` is `False`. Do not crash startup.
4. Map provider errors to `AppError` (503 `OCR_UNAVAILABLE` / `PROVIDER_UNAVAILABLE`, or a new UPPER_SNAKE code).
5. Add settings to `app/core/config.py` and `.env.example` (empty values for keys). Never put real keys anywhere.
6. Branch in the factory on the settings value. `MOCK_MODE=true` must still return the mock.
7. Add the dependency with `uv add <pkg>`. Ask the user first if the package is large (paddle, torch, whisper models).
8. Tests: unit test the adapter with the provider client faked. Do not call paid APIs or download models in tests.
9. Update the README endpoint and status table if status changes.

## Check against the brief

- Latency budget is 1–3 s end to end. Note measured time per call in the PR description.
- Engine choice and cost model are open decisions. Do not switch the default provider without the user saying so.
