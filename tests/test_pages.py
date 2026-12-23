"""GitHub Pages 용 Swagger 페이지 (#102).

계약 파일(openapi.json)을 읽고, 외부 스크립트는 버전·무결성을 고정한다.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE = (ROOT / "pages" / "index.html").read_text(encoding="utf-8")
WORKFLOW = (ROOT / ".github" / "workflows" / "pages.yml").read_text(encoding="utf-8")

# <script src=...> 와 <link href=...> 태그 전체
CDN_TAGS = re.findall(r"<(?:script|link)\b[^>]*https://[^>]*>", PAGE)


def test_page_reads_openapi_contract():
    assert 'url: "openapi.json"' in PAGE


def test_try_it_out_is_off():
    # 정적 페이지에는 서버가 없어 호출하면 실패한다
    assert "supportedSubmitMethods: []" in PAGE


def test_cdn_files_are_pinned_with_integrity():
    assert len(CDN_TAGS) == 2  # css, js
    for tag in CDN_TAGS:
        assert re.search(r"swagger-ui-dist@\d+\.\d+\.\d+/", tag), tag  # @latest 금지
        assert re.search(r'integrity="sha384-[A-Za-z0-9+/=]+"', tag), tag
        assert 'crossorigin="anonymous"' in tag


def test_workflow_publishes_page_and_contract():
    assert "cp pages/index.html _site/index.html" in WORKFLOW
    assert "cp docs/openapi.json _site/openapi.json" in WORKFLOW
    assert "- docs/openapi.json" in WORKFLOW  # 계약이 바뀌면 다시 올린다
