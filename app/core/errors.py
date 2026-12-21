"""공통 오류 규격: {"error": {"code": "...", "message": "..."}}"""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class AppError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        # 예: 429 의 Retry-After
        self.headers = headers


# pydantic 오류 종류 중 "너무 많음·너무 김"
TOO_LARGE_TYPES = {"too_long", "string_too_long"}


def _loc(error: dict) -> str:
    return ".".join(str(p) for p in error.get("loc", []) if p not in ("body", "query"))


def error_body(code: str, message: str) -> dict:
    return {"error": {"code": code, "message": message}}


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=error_body(exc.code, exc.message),
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        errors = exc.errors()
        # 개수·길이 상한 초과(items 50개, text 1,000자)는 명세대로 413
        too_large = [e for e in errors if e.get("type") in TOO_LARGE_TYPES]
        if too_large:
            loc = _loc(too_large[0])
            return JSONResponse(
                status_code=413,
                content=error_body("PAYLOAD_TOO_LARGE", f"{loc}: {too_large[0].get('msg')}"),
            )
        first = errors[0] if errors else {}
        loc = _loc(first)
        message = f"{loc}: {first.get('msg', 'invalid request')}" if loc else "invalid request"
        return JSONResponse(status_code=400, content=error_body("INVALID_REQUEST", message))

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}.get(exc.status_code, "HTTP_ERROR")
        return JSONResponse(status_code=exc.status_code, content=error_body(code, str(exc.detail)))

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, __: Exception) -> JSONResponse:
        return JSONResponse(status_code=500, content=error_body("INTERNAL_ERROR", "internal error"))
