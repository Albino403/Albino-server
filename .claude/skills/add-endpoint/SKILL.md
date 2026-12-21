---
name: add-endpoint
description: Add or change an HTTP endpoint in Albino Server (FastAPI, /api/v1). Use for new routes such as subtitle stream, read-aloud page data, sessions, glossary, or changes to existing request and response shapes.
---

# Add an endpoint

## Steps

1. Schemas first in `app/schemas/<resource>.py`. Extend `CamelModel`. Add `Field` limits on lists and strings (see `TranslationRequest`).
2. Router in `app/api/v1/<resource>.py` with `router = APIRouter(tags=["<resource>"])`. Register it in `app/api/v1/router.py`.
3. Get engines, cache and settings only through the `*Dep` types in `app/api/deps.py`. No globals.
4. Put logic in `app/services/`, keep the route thin. Reuse `run_ocr` and `translate_with_cache`.
5. Errors: raise `AppError`. Validation errors already become 400 `INVALID_REQUEST`.
6. Multipart form fields use `Form(alias="camelCase")`. Images go through `read_image` (memory only).
7. Tests in `tests/`: happy path in mock mode, each error code the route can return, camelCase keys in the JSON.
8. Update the endpoint table in `README.md`.

## Product notes

- Subtitle and read-aloud outputs are consumed by a browser source and by screen readers. Push plain text, stable IDs, and timestamps. No HTML in text fields.
- Live subtitle delivery (SSE or WebSocket) is not built yet. Propose the transport to the user before building it.
- Response shape changes break the client team. Call them out in the final message.
