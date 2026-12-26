"""공개 라이선스 실제 스크린샷 받기 (#7): 위키미디어 공용의 오픈소스 게임·오픈 무비 화면.

    uv run python scripts/fetch_real_screenshots.py            # tests/images/real/ 에 받는다
    uv run python scripts/fetch_real_screenshots.py --dir <폴더>

- 게임 화면(menu·other)은 원본 그대로 받는다.
- 자막(subtitle)·대화창(dialog)은 공개 영상 프레임·게임 화면을 1920×1080 으로 맞춘 뒤
  흔한 자막·대화창 모양으로 영어 문장을 그려 넣는다 (배경은 실제, 글자는 합성).
- 이미지는 저장소에 올리지 않는다 (`.gitignore`). 정답은 `tests/images/real/labels.json`.
- 출처·라이선스는 아래 SOURCES 와 labels.json 의 source 에 적는다.
"""

import argparse
import io
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
COMMONS = "https://upload.wikimedia.org/wikipedia/commons/"
USER_AGENT = "albino-ocr-benchmark/0.1"
CANVAS = (1920, 1080)

# 자막·대화창 글꼴. 없으면 Pillow 기본 글꼴 (Windows·Linux 에서도 돌게)
FONT_DIRS = [
    Path("/System/Library/Fonts/Supplemental"),
    Path("C:/Windows/Fonts"),
    Path("/usr/share/fonts/truetype/dejavu"),
]
FONT_FILES = {
    "regular": ["Arial.ttf", "arial.ttf", "DejaVuSans.ttf"],
    "bold": ["Arial Bold.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"],
    "serif": ["Georgia.ttf", "georgia.ttf", "DejaVuSerif.ttf"],
}


@dataclass(frozen=True)
class Overlay:
    """배경 위에 그릴 글자.

    style: outline(흰 글자 검은 테두리), box(반투명 상자), dialog(대화창).
    """

    style: str
    lines: list[str]
    speaker: str = ""
    color: tuple[int, int, int] = (255, 255, 255)
    font: str = "bold"


@dataclass(frozen=True)
class Source:
    name: str
    path: str  # COMMONS 아래 경로
    license: str
    note: str
    overlay: Overlay | None = None
    crop: tuple[int, int, int, int] | None = None  # 게임 화면만 남기기 (브라우저·작업 표시줄 빼기)


SOURCES = [
    Source(
        "menu_01.png",
        "a/aa/Menu_SuperTuxKart_in_English.png",
        "CC BY-SA 4.0",
        "SuperTuxKart 메인 메뉴",
    ),
    Source(
        "menu_02.jpg",
        "0/0e/Freecol_095_01.jpg",
        "CC0",
        "FreeCol 대륙 회의 화면 (블랙레터 제목)",
    ),
    Source(
        "menu_03.png",
        "thumb/f/f7/Veloren_Charakter_Screenshot_2023.02.09_-_16.08.44.06.png/"
        "1920px-Veloren_Charakter_Screenshot_2023.02.09_-_16.08.44.06.png",
        "GPLv3",
        "Veloren 캐릭터 만들기 (원본 7680×4320 의 1920 축소본)",
    ),
    Source(
        "other_01.png",
        "a/a4/Openttd_interface.png",
        "GPL",
        "OpenTTD 게임 화면 (작은 픽셀 글꼴)",
    ),
    Source(
        "other_02.png",
        "a/a5/Fciv-net-screenshot-2023-03-05.png",
        "GPL",
        "Freeciv-web 브라우저 게임, 게임 영역만 1920×970 (지도 위 도시 이름, 알림 창)",
        crop=(0, 82, 1920, 1052),
    ),
    Source(
        "other_03.jpg",
        "b/b4/Freecol_095_03.jpg",
        "GPL",
        "FreeCol 식민지 화면",
    ),
    Source(
        "subtitle_01.png",
        "thumb/0/06/Sintel_trailer-1080p.ogv/1920px-seek%3D15-Sintel_trailer-1080p.ogv.jpg",
        "CC BY 3.0 (Blender Foundation)",
        "Sintel 예고편 15초, 어두운 장면 + 흰 자막",
        Overlay("outline", ["I've been searching for him", "for a very long time."]),
    ),
    Source(
        "subtitle_02.png",
        "thumb/0/06/Sintel_trailer-1080p.ogv/1920px-seek%3D30-Sintel_trailer-1080p.ogv.jpg",
        "CC BY 3.0 (Blender Foundation)",
        "Sintel 예고편 30초, 밝은 하늘 + 흰 자막 (대비 낮음)",
        Overlay("outline", ["Get back here!"]),
    ),
    Source(
        "subtitle_03.png",
        "thumb/c/cb/Tears_of_Steel_1080p.webm/1920px-seek%3D300-Tears_of_Steel_1080p.webm.jpg",
        "CC BY 3.0 (Blender Foundation)",
        "Tears of Steel 300초, 복잡한 배경 + 반투명 상자 자막",
        Overlay("box", ["We have to shut it down", "before it reaches the city."], font="regular"),
    ),
    Source(
        "subtitle_04.png",
        "thumb/c/cb/Tears_of_Steel_1080p.webm/1920px-seek%3D500-Tears_of_Steel_1080p.webm.jpg",
        "CC BY 3.0 (Blender Foundation)",
        "Tears of Steel 500초, 밝은 배경 + 노란 자막",
        Overlay("outline", ["Is anybody out there?"], color=(255, 230, 60)),
    ),
    Source(
        "dialog_01.png",
        "1/12/0_A.D._-_A_moody_place.png",
        "CC BY-SA 3.0",
        "0 A.D. 게임 화면 + 대화창",
        Overlay(
            "dialog",
            ["The bridge collapsed last night.", "We need to find another way across."],
            speaker="Elder Maren",
            font="serif",
        ),
    ),
    Source(
        "dialog_02.png",
        "4/4a/STK_track_1.png",
        "CC BY 1.0",
        "SuperTuxKart 트랙 + 대화창",
        Overlay(
            "dialog",
            ["Welcome to the race! Collect gifts", "to get items and stay on the track."],
            speaker="Gnu",
        ),
    ),
    Source(
        "dialog_03.png",
        "c/c9/STK_track_4.png",
        "CC BY 1.0",
        "SuperTuxKart 트랙 + 대화창 (작은 글자)",
        Overlay(
            "dialog",
            ["Press the fire button to use your item."],
            speaker="Tutorial",
            font="regular",
        ),
    ),
]


def load_font(kind: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for folder in FONT_DIRS:
        for name in FONT_FILES[kind]:
            path = folder / name
            if path.exists():
                return ImageFont.truetype(str(path), size)
    return ImageFont.load_default(size)


def cover(image: Image.Image, size: tuple[int, int] = CANVAS) -> Image.Image:
    """비율을 유지해 size 를 꽉 채우도록 키우고 가운데를 자른다."""
    w, h = size
    scale = max(w / image.width, h / image.height)
    resized = image.convert("RGB").resize(
        (round(image.width * scale), round(image.height * scale)), Image.Resampling.LANCZOS
    )
    left = (resized.width - w) // 2
    top = (resized.height - h) // 2
    return resized.crop((left, top, left + w, top + h))


def draw_overlay(image: Image.Image, overlay: Overlay) -> Image.Image:
    """배경 위에 자막·대화창을 그린다. 배경은 CANVAS 크기로 맞춘다."""
    base = cover(image).convert("RGBA")
    layer = Image.new("RGBA", base.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    w, h = base.size

    if overlay.style == "dialog":
        font = load_font(overlay.font, 40)
        name_font = load_font("bold", 36)
        box = (120, h - 330, w - 120, h - 60)
        draw.rounded_rectangle(
            box, radius=18, fill=(10, 14, 30, 200), outline=(220, 200, 140, 255), width=4
        )
        if overlay.speaker:
            draw.text(
                (box[0] + 40, box[1] + 28),
                overlay.speaker,
                font=name_font,
                fill=(250, 210, 90, 255),
            )
        y = box[1] + 95
        for line in overlay.lines:
            draw.text((box[0] + 40, y), line, font=font, fill=overlay.color + (255,))
            y += 58
    else:
        font = load_font(overlay.font, 54)
        gap = 70
        y = h - 90 - gap * len(overlay.lines)
        for line in overlay.lines:
            left, top, right, bottom = draw.textbbox((0, 0), line, font=font)
            x = (w - (right - left)) // 2
            if overlay.style == "box":
                draw.rectangle(
                    (x - 18, y + top - 10, x + right - left + 18, y + bottom + 10),
                    fill=(0, 0, 0, 150),
                )
                draw.text((x, y), line, font=font, fill=overlay.color + (255,))
            else:
                draw.text(
                    (x, y),
                    line,
                    font=font,
                    fill=overlay.color + (255,),
                    stroke_width=4,
                    stroke_fill=(0, 0, 0, 255),
                )
            y += gap
    return Image.alpha_composite(base, layer).convert("RGB")


def download(path: str, attempts: int = 5) -> bytes:
    """위키미디어에서 받는다. 요청 제한(429)이면 기다렸다가 다시 시도한다."""
    request = urllib.request.Request(COMMONS + path, headers={"User-Agent": USER_AGENT})
    for attempt in range(attempts):
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read()
        except urllib.error.HTTPError as exc:
            if exc.code != 429 or attempt == attempts - 1:
                raise
            wait = int(exc.headers.get("Retry-After") or 0) or 15 * (attempt + 1)
            print(f"요청 제한, {wait}초 뒤 다시 시도")
            time.sleep(wait)
    raise RuntimeError("unreachable")


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--dir", type=Path, default=ROOT / "tests" / "images" / "real")
    ap.add_argument("--force", action="store_true", help="이미 있는 파일도 다시 받는다")
    args = ap.parse_args()
    args.dir.mkdir(parents=True, exist_ok=True)

    for source in SOURCES:
        target = args.dir / source.name
        if target.exists() and not args.force:
            print(f"있음  {source.name}")
            continue
        data = download(source.path)
        image = Image.open(io.BytesIO(data))
        if source.overlay:
            image = draw_overlay(image, source.overlay)
            image.save(target)
        elif source.crop:
            image = image.crop(source.crop)
            image.save(target)
        else:
            target.write_bytes(data)
        print(f"받음  {source.name}  {image.width}x{image.height}  {source.license}  {source.note}")
        time.sleep(3)  # 위키미디어 요청 제한 (429) 피하기
    return 0


if __name__ == "__main__":
    sys.exit(main())
