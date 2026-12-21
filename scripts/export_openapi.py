"""API 계약 파일 생성 (#8): FastAPI 가 만든 OpenAPI 문서를 docs/openapi.json 에 저장한다.

    uv run python scripts/export_openapi.py

API 를 바꾸면 다시 실행해 커밋한다 (tests/test_openapi.py 가 파일이 최신인지 확인).
Flutter 팀은 이 파일로 DTO 를 맞추고, 노션 API 명세서에도 이 파일 기준으로 반영한다.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.main import create_app  # noqa: E402

OUTPUT = ROOT / "docs" / "openapi.json"


def render() -> str:
    return json.dumps(create_app().openapi(), ensure_ascii=False, indent=2) + "\n"


def main() -> None:
    OUTPUT.write_text(render(), encoding="utf-8")
    print(f"저장: {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
