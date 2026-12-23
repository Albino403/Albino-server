from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


def examples(*items: dict) -> ConfigDict:
    """Swagger(/docs) 에 보일 예시 (#100). CamelModel 의 설정에 합쳐진다.

    예시는 JSON 모양(camelCase)으로 쓴다. tests/test_openapi_docs.py 가 모델로 검증한다.
    """
    return ConfigDict(json_schema_extra={"examples": list(items)})


class CamelModel(BaseModel):
    """JSON은 camelCase(frameId), 파이썬 코드는 snake_case(frame_id)."""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


# 기운 상자 네 점 [[x, y], ...]: 읽는 방향 기준 왼쪽 위부터 시계 방향, 원본 프레임 픽셀 (OCR-08)
Polygon = list[tuple[int, int]]

# 예: 뒤집힌 글자 180, 위로 읽는 세로 글자 -90
ANGLE_DESCRIPTION = "읽는 방향 기울기(도). 0 = 똑바로, 시계 방향이 +, 범위 (-180, 180]"
POLYGON_DESCRIPTION = (
    "글자를 감싸는 기운 상자 네 점 [[x, y], ...], 읽는 방향 기준 왼쪽 위부터 시계 방향"
)


class BBox(CamelModel):
    """원본 프레임 기준 픽셀 좌표, 원점은 왼쪽 위."""

    x: int
    y: int
    width: int
    height: int


class ErrorBody(CamelModel):
    code: str
    message: str


class ErrorResponse(CamelModel):
    """모든 오류 응답 형식: {"error": {"code", "message"}}"""

    error: ErrorBody


# 상태 코드별 OpenAPI 설명. 코드 이름은 노션 API 명세서 오류 표 기준
# 자막 주소에 쓰는 세션 ID: 영문·숫자·-·_·. 만 (UUID 권장)
SESSION_ID_PATTERN = r"^[A-Za-z0-9._-]{1,128}$"
# 낭독 페이지 읽기 토큰: HMAC 16바이트의 URL-safe base64 (22자)
READ_TOKEN_PATTERN = r"^[A-Za-z0-9_-]{22}$"

_ERROR_DOCS = {
    400: "INVALID_REQUEST · UNSUPPORTED_LANGUAGE",
    401: "UNAUTHORIZED (APP_TOKEN 을 설정한 서버에서 X-App-Token 헤더가 없거나 틀림)",
    403: "FORBIDDEN (이 PC 밖에서 자막 페이지 접근, OVERLAY_ALLOW_REMOTE=false)",
    404: "NOT_FOUND (낭독 주소의 방송 세션이 없음: 아직 시작 전이거나 서버 재시작으로 주소가 바뀜)",
    413: "PAYLOAD_TOO_LARGE (이미지 크기, 문장 개수·길이 초과)",
    415: "UNSUPPORTED_MEDIA_TYPE (PNG·JPEG 아님)",
    422: "IMAGE_DECODE_FAILED",
    429: "RATE_LIMITED (Retry-After 헤더: 기다릴 초) · TOO_MANY_VIEWERS (낭독 페이지 접속 수 초과)",
    500: "INTERNAL_ERROR",
    503: "OCR_UNAVAILABLE · PROVIDER_UNAVAILABLE",
    504: "TIMEOUT",
}


def error_responses(*statuses: int) -> dict[int | str, dict]:
    """라우트 데코레이터의 responses= 에 넣어 OpenAPI 문서에 오류 형식을 보인다."""
    return {s: {"model": ErrorResponse, "description": _ERROR_DOCS[s]} for s in statuses}
