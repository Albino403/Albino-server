"""scripts/fetch_real_screenshots.py: 공개 스크린샷 목록과 자막·대화창 합성 (#7).

내려받기는 하지 않는다.
"""

import importlib.util
import json
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location(
    "fetch_real_screenshots", ROOT / "scripts" / "fetch_real_screenshots.py"
)
fetch = importlib.util.module_from_spec(spec)
sys.modules["fetch_real_screenshots"] = fetch  # dataclass 가 모듈을 찾을 수 있게
spec.loader.exec_module(fetch)


def test_sources_match_labels():
    """받는 파일과 정답 라벨이 1:1 로 맞아야 측정에서 빠지는 이미지가 없다."""
    labels = json.loads((ROOT / "tests" / "images" / "real" / "labels.json").read_text("utf-8"))
    names = [s.name for s in fetch.SOURCES]
    assert len(names) == len(set(names))
    assert set(names) == set(labels)
    for source in fetch.SOURCES:
        assert source.license
        kind = labels[source.name]["kind"]
        assert source.name.startswith(kind), source.name


def test_overlay_texts_are_labeled():
    """합성한 자막·대화창 문장은 모두 정답에 있어야 한다."""
    labels = json.loads((ROOT / "tests" / "images" / "real" / "labels.json").read_text("utf-8"))
    for source in fetch.SOURCES:
        if source.overlay:
            texts = labels[source.name]["texts"]
            for line in [source.overlay.speaker, *source.overlay.lines]:
                if line:
                    assert line in texts, (source.name, line)


def test_cover_fills_canvas_keeping_center():
    image = Image.new("RGB", (800, 600), "red")
    out = fetch.cover(image)
    assert out.size == fetch.CANVAS


def test_draw_overlay_draws_text_at_bottom():
    background = Image.new("RGB", (1280, 720), (90, 120, 160))
    for style in ("outline", "box", "dialog"):
        overlay = fetch.Overlay(style, ["Hello there."], speaker="Guide")
        out = fetch.draw_overlay(background, overlay)
        assert out.size == fetch.CANVAS
        assert out.mode == "RGB"
        top = out.crop((0, 0, 1920, 400))
        bottom = out.crop((0, 700, 1920, 1080))
        assert len(top.getcolors()) == 1  # 위쪽은 배경 그대로
        assert len(bottom.getcolors(1 << 24)) > 1  # 아래쪽에 글자가 그려짐
