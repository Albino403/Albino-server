"""바뀐 영역만 다시 OCR (#111).

가짜 엔진은 색칠한 상자를 '글자'로 읽는다. 잘라 낸 영역을 받아도 그 안의 상자만 읽으므로
화면 전체 OCR 과 부분 OCR 의 결과를 그대로 비교할 수 있다.
"""

import asyncio
import io

from PIL import Image, ImageChops, ImageDraw, ImageFont

from app.core.config import Settings
from app.services.frame import recognize_frame
from app.services.ocr import OcrLine
from app.services.ocr.partial import (
    MAX_REGIONS,
    Thumbnail,
    changed_regions,
    make_thumbnail,
    recognize_regions,
)
from app.services.session import SessionStore

SIZE = (1280, 720)
BACKGROUND = (24, 28, 36)
COLORS = {
    "Quest log": (250, 60, 60),
    "Hello traveler": (60, 250, 60),
    "Welcome back": (60, 60, 250),
    "Gold 120": (250, 250, 60),
    "Open the gate": (250, 60, 250),
}


class ColorEngine:
    """COLORS 의 색으로 칠한 상자를 그 글자로 읽는 가짜 OCR."""

    name = "color"
    supports_partial = True

    def __init__(self) -> None:
        self.calls: list[tuple[int, int]] = []

    @property
    def ready(self) -> bool:
        return True

    def recognize(self, image: Image.Image) -> list[OcrLine]:
        self.calls.append(image.size)
        rgb = image.convert("RGB")
        lines = []
        for text, color in COLORS.items():
            pairs = zip(rgb.split(), color, strict=True)
            bands = [b.point(lambda v, c=c: 255 if v == c else 0) for b, c in pairs]
            mask = ImageChops.multiply(ImageChops.multiply(bands[0], bands[1]), bands[2])
            box = mask.getbbox()
            if box:
                x0, y0, x1, y1 = box
                lines.append(OcrLine(text=text, confidence=0.99, bbox=(x0, y0, x1 - x0, y1 - y0)))
        return sorted(lines, key=lambda ln: (ln.bbox[1], ln.bbox[0]))


class NoPartialEngine(ColorEngine):
    supports_partial = False


def scene(boxes: dict[str, tuple[int, int, int, int]], background=BACKGROUND, size=SIZE) -> bytes:
    """{글자: (x, y, w, h)} 를 칠한 PNG."""
    img = Image.new("RGB", size, background)
    draw = ImageDraw.Draw(img)
    for text, (x, y, w, h) in boxes.items():
        draw.rectangle((x, y, x + w - 1, y + h - 1), fill=COLORS[text])
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


BASE = {
    "Quest log": (40, 30, 200, 24),
    "Gold 120": (1100, 30, 120, 24),
    "Hello traveler": (100, 560, 500, 30),
}


def settings(**kw) -> Settings:
    return Settings(_env_file=None, ocr_min_confidence=0.5, **kw)


def recognize(engine, sessions, data, session_id="s1", **kw):
    return asyncio.run(recognize_frame(settings(**kw), engine, sessions, data, session_id, None))


def summary(frame):
    return [(b.text, b.bbox.x, b.bbox.y, b.bbox.width, b.bbox.height) for b in frame.blocks]


def full_ocr(data):
    """같은 이미지를 세션 없이(화면 전체) 읽은 결과."""
    return summary(recognize(ColorEngine(), SessionStore(60), data, session_id=None))


# ---------- recognize_frame ----------


def test_second_frame_reads_only_changed_region():
    engine, sessions = ColorEngine(), SessionStore(60)
    recognize(engine, sessions, scene(BASE))
    assert engine.calls == [SIZE]  # 첫 프레임은 전체

    second = scene({**{k: v for k, v in BASE.items() if k != "Hello traveler"},
                    "Welcome back": (100, 560, 500, 30)})  # fmt: skip
    frame = recognize(engine, sessions, second)

    assert len(engine.calls) == 2
    w, h = engine.calls[1]
    assert w * h < SIZE[0] * SIZE[1] * 0.2  # 대사 영역만 읽었다
    assert summary(frame) == full_ocr(second)  # 결과는 전체 OCR 과 같다
    changed = {b.text: b.changed for b in frame.blocks}
    assert changed == {"Quest log": False, "Gold 120": False, "Welcome back": True}
    assert [b.id for b in frame.blocks] == ["b1", "b2", "b3"]
    assert frame.previous_texts == ["Hello traveler"]


def test_disappeared_text_is_removed():
    engine, sessions = ColorEngine(), SessionStore(60)
    recognize(engine, sessions, scene(BASE))
    without = {k: v for k, v in BASE.items() if k != "Hello traveler"}
    frame = recognize(engine, sessions, scene(without))
    assert [b.text for b in frame.blocks] == ["Quest log", "Gold 120"]
    assert frame.previous_texts == ["Hello traveler"]


def test_text_partly_changed_is_read_whole():
    """바뀐 픽셀이 문장 일부뿐이어도 그 문장은 통째로 다시 읽는다 (반만 읽히지 않게)."""
    engine, sessions = ColorEngine(), SessionStore(60)
    recognize(engine, sessions, scene(BASE))
    longer = {**BASE, "Hello traveler": (100, 560, 640, 30)}  # 오른쪽만 늘어남
    frame = recognize(engine, sessions, scene(longer))
    assert engine.calls[1] != SIZE
    assert summary(frame) == full_ocr(scene(longer))


def test_same_pixels_reuse_previous_without_ocr():
    """바이트는 달라도(압축 차이) 픽셀이 같으면 OCR 없이 직전 문장을 쓴다."""
    engine, sessions = ColorEngine(), SessionStore(60)
    first = scene(BASE)
    recognize(engine, sessions, first)
    img = Image.open(io.BytesIO(first))
    buf = io.BytesIO()
    img.save(buf, format="PNG", compress_level=1)
    assert buf.getvalue() != first

    frame = recognize(engine, sessions, buf.getvalue())
    assert engine.calls == [SIZE]
    assert not frame.skipped  # 해시가 달라 '같은 프레임' 생략과는 다르다
    assert summary(frame) == full_ocr(first)
    assert not any(b.changed for b in frame.blocks)


def test_large_change_falls_back_to_full_ocr():
    engine, sessions = ColorEngine(), SessionStore(60)
    recognize(engine, sessions, scene(BASE))
    recognize(engine, sessions, scene(BASE, background=(200, 200, 200)))  # 장면 전환
    assert engine.calls == [SIZE, SIZE]


def test_size_change_falls_back_to_full_ocr():
    engine, sessions = ColorEngine(), SessionStore(60)
    recognize(engine, sessions, scene(BASE))
    recognize(engine, sessions, scene(BASE, size=(1300, 720)))
    assert engine.calls == [SIZE, (1300, 720)]


def test_full_ocr_when_disabled_without_session_or_support():
    changed = {**BASE, "Gold 120": (1100, 30, 120, 24), "Open the gate": (500, 300, 200, 24)}
    cases = [
        (ColorEngine(), {"ocr_partial": False}, "s1"),
        (ColorEngine(), {}, None),
        (NoPartialEngine(), {}, "s1"),
    ]
    for engine, kw, session_id in cases:
        sessions = SessionStore(60)
        recognize(engine, sessions, scene(BASE), session_id=session_id, **kw)
        recognize(engine, sessions, scene(changed), session_id=session_id, **kw)
        assert engine.calls == [SIZE, SIZE], (kw, session_id)


def test_session_keeps_thumbnail_only_when_partial_is_used():
    sessions = SessionStore(60)
    recognize(ColorEngine(), sessions, scene(BASE))
    thumb = sessions.get("s1").thumbnail
    assert thumb is not None and thumb.source_size == SIZE
    assert max(thumb.image.size) <= 640

    recognize(ColorEngine(), sessions, scene(BASE), session_id="s2", ocr_partial=False)
    assert sessions.get("s2").thumbnail is None

    sessions.delete("s1")
    assert sessions.get("s1") is None


# ---------- changed_regions ----------


def thumb(img: Image.Image) -> Thumbnail:
    return make_thumbnail(img)


def blank(size=(1920, 1080)) -> Image.Image:
    return Image.new("RGB", size, BACKGROUND)


def with_text(img: Image.Image, xy, text, size=14) -> Image.Image:
    out = img.copy()
    ImageDraw.Draw(out).text(xy, text, font=ImageFont.load_default(size=size), fill="white")
    return out


def test_identical_frames_have_no_regions():
    img = with_text(blank(), (100, 100), "Gold: 120")
    assert changed_regions(thumb(img), thumb(img.copy()), [], 0.4) == []


def test_one_small_digit_change_is_found():
    a = with_text(blank(), (1700, 20), "Gold: 120")
    b = with_text(blank(), (1700, 20), "Gold: 125")
    regions = changed_regions(thumb(a), thumb(b), [], 0.4)
    assert len(regions) == 1
    x, y, w, h = regions[0]
    assert x < 1780 and x + w > 1750 and y <= 20 and y + h >= 34


def test_region_grows_to_cover_previous_text_box():
    a = with_text(blank(), (1700, 20), "Gold: 120")
    b = with_text(blank(), (1700, 20), "Gold: 125")
    regions = changed_regions(thumb(a), thumb(b), [(1700, 22, 70, 14)], 0.4)
    x, y, w, h = regions[0]
    assert x <= 1700 and x + w >= 1770


def test_jpeg_noise_is_ignored():
    img = with_text(blank(), (100, 100), "Hello there traveler", size=30)

    def jpeg(quality):
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=quality)
        return Image.open(io.BytesIO(buf.getvalue())).convert("RGB")

    assert changed_regions(thumb(jpeg(80)), thumb(jpeg(70)), [], 0.4) == []


def test_far_apart_changes_are_separate_regions():
    a = blank()
    b = with_text(with_text(blank(), (100, 100), "Top"), (1500, 900), "Bottom")
    regions = changed_regions(thumb(a), thumb(b), [], 0.4)
    assert len(regions) == 2
    assert regions[0][1] < regions[1][1]  # 위에서 아래 순


def test_too_many_regions_are_merged_into_one():
    b = blank()
    for i in range(MAX_REGIONS + 2):
        b = with_text(b, (100 + i * 300, 100 + i * 50), "x")
    regions = changed_regions(thumb(blank()), thumb(b), [], 1.0)
    assert len(regions) == 1


def test_wide_change_or_missing_previous_means_full_ocr():
    a, b = blank(), Image.new("RGB", (1920, 1080), "white")
    assert changed_regions(thumb(a), thumb(b), [], 0.4) is None
    assert changed_regions(None, thumb(a), [], 0.4) is None
    assert changed_regions(thumb(blank((1280, 720))), thumb(a), [], 0.4) is None


def test_recognize_regions_restores_original_coordinates():
    class Fixed:
        name = "fixed"

        def recognize(self, image):
            return [OcrLine("Hi", 0.9, (2, 3, 10, 5), polygon=((2, 3), (12, 3), (12, 8), (2, 8)))]

    lines = recognize_regions(Fixed(), blank(), [(100, 200, 50, 40), (300, 400, 50, 40)])
    assert [ln.bbox for ln in lines] == [(102, 203, 10, 5), (302, 403, 10, 5)]
    assert lines[0].polygon == ((102, 203), (112, 203), (112, 208), (102, 208))
