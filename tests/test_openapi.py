"""docs/openapi.json 이 지금 API 와 같은지 (#8). 다르면 export_openapi.py 를 다시 실행한다."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location(
    "export_openapi", ROOT / "scripts" / "export_openapi.py"
)
export = importlib.util.module_from_spec(spec)
spec.loader.exec_module(export)


def test_openapi_file_is_up_to_date():
    saved = json.loads((ROOT / "docs" / "openapi.json").read_text(encoding="utf-8"))
    current = json.loads(export.render())
    assert saved == current, (
        "API 가 바뀌었는데 docs/openapi.json 이 예전 것이다. "
        "`uv run python scripts/export_openapi.py` 를 실행해 커밋하고 Flutter 팀에 알린다."
    )


def test_openapi_has_all_endpoints():
    paths = json.loads(export.render())["paths"]
    assert {
        "/api/v1/health",
        "/api/v1/ocr",
        "/api/v1/translations",
        "/api/v1/screen-translations",
        "/api/v1/sessions/{session_id}",
        "/api/v1/subtitles/{session_id}/events",
        "/overlay/{session_id}",
    } <= set(paths)
