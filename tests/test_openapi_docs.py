"""Swagger(/docs) 표시 확인 (#100): 토큰 입력칸, 한국어 제목, 소개 글, 예시."""

import pytest

from app.schemas.health import HealthResponse
from app.schemas.ocr import OcrResponse
from app.schemas.screen_translation import ScreenTranslationResponse
from app.schemas.translation import TranslationRequest, TranslationResponse

APP_ONLY = [
    ("/api/v1/ocr", "post"),
    ("/api/v1/translations", "post"),
    ("/api/v1/screen-translations", "post"),
    ("/api/v1/sessions/{session_id}", "delete"),
]


@pytest.fixture
def spec(client):
    return client.get("/openapi.json").json()


def test_docs_page_opens(client):
    assert client.get("/docs").status_code == 200


def test_app_token_scheme_is_declared(spec):
    scheme = spec["components"]["securitySchemes"]["AppToken"]
    assert scheme == {**scheme, "type": "apiKey", "in": "header", "name": "X-App-Token"}


@pytest.mark.parametrize(("path", "method"), APP_ONLY)
def test_app_routes_ask_for_token(spec, path, method):
    assert spec["paths"][path][method]["security"] == [{"AppToken": []}]


def test_health_needs_no_token(spec):
    assert "security" not in spec["paths"]["/api/v1/health"]["get"]


def test_every_operation_has_korean_summary(spec):
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            summary = op.get("summary", "")
            # 함수 이름에서 만든 영어 제목("Ocr", "Health")이 아니라 한국어 제목
            assert any("가" <= ch <= "힣" for ch in summary), f"{method.upper()} {path}: {summary}"
            assert op.get("description"), f"{method.upper()} {path} 설명 없음"


def test_intro_explains_token_errors_and_websocket(spec):
    text = spec["info"]["description"]
    for needle in ("X-App-Token", "Authorize", '{"error"', "/api/v1/stream", '"type": "frame"'):
        assert needle in text
    used = {tag for ops in spec["paths"].values() for op in ops.values() for tag in op["tags"]}
    assert used <= {tag["name"] for tag in spec["tags"]}


@pytest.mark.parametrize(
    "model",
    [
        HealthResponse,
        OcrResponse,
        ScreenTranslationResponse,
        TranslationRequest,
        TranslationResponse,
    ],
)
def test_examples_match_model(model):
    """예시가 실제 모델과 어긋나지 않는다: 검증을 통과하고, 다시 JSON 으로 바꾸면 같은 모양이다."""
    examples = model.model_json_schema()["examples"]
    assert examples
    for example in examples:
        parsed = model.model_validate(example)
        assert parsed.model_dump(mode="json", by_alias=True) == example
