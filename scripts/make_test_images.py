"""OCR PoC용 합성 테스트 이미지 + 정답(ground truth) 생성.

게임 메뉴 / 간판 / NPC 대화창 / 영상 자막 화면을 카테고리별 3장씩 만들고,
각 문장의 원문과 bbox(원본 픽셀, x/y/width/height)를 ground_truth.json 에 저장한다.
실제 게임·영상 스크린샷은 tests/images/real/ 에 따로 넣는다 (정답 없음).

    uv run python scripts/make_test_images.py
"""

import json
import random
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

OUT = Path(__file__).resolve().parent.parent / "tests" / "images"
W, H = 1280, 720

FONT_CANDIDATES = {
    "sans": ["/System/Library/Fonts/Supplemental/Arial.ttf", "C:/Windows/Fonts/arial.ttf"],
    "bold": ["/System/Library/Fonts/Supplemental/Arial Bold.ttf", "C:/Windows/Fonts/arialbd.ttf"],
    "serif": ["/System/Library/Fonts/Supplemental/Georgia.ttf", "C:/Windows/Fonts/georgia.ttf"],
    "impact": ["/System/Library/Fonts/Supplemental/Impact.ttf", "C:/Windows/Fonts/impact.ttf"],
    "verdana": ["/System/Library/Fonts/Supplemental/Verdana.ttf", "C:/Windows/Fonts/verdana.ttf"],
    "trebuchet": [
        "/System/Library/Fonts/Supplemental/Trebuchet MS.ttf",
        "C:/Windows/Fonts/trebuc.ttf",
    ],
}


def font(name: str, size: int) -> ImageFont.FreeTypeFont:
    for path in FONT_CANDIDATES[name]:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    sys.exit(f"font not found: {name}")


class Scene:
    def __init__(self, bg: Image.Image) -> None:
        self.img = bg.convert("RGB")
        self.draw = ImageDraw.Draw(self.img)
        self.lines: list[dict] = []

    def text(self, xy, s, f, fill, stroke=0, stroke_fill=None) -> None:
        self.draw.text(xy, s, font=f, fill=fill, stroke_width=stroke, stroke_fill=stroke_fill)
        x0, y0, x1, y1 = self.draw.textbbox(xy, s, font=f, stroke_width=stroke)
        self.lines.append(
            {"text": s, "bbox": {"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0}}
        )

    def centered(self, cy, s, f, fill, **kw) -> None:
        w = self.draw.textlength(s, font=f)
        self.text(((W - w) / 2, cy), s, f, fill, **kw)


def gradient(c1, c2) -> Image.Image:
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        d.line(
            [(0, y), (W, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(c1, c2, strict=True))
        )
    return img


def noisy_scene(rng: random.Random, blur: int = 12) -> Image.Image:
    """사진/영상 배경 흉내: 랜덤 색 블록 + 블러."""
    img = gradient(
        tuple(rng.randint(20, 120) for _ in range(3)), tuple(rng.randint(60, 200) for _ in range(3))
    )
    d = ImageDraw.Draw(img)
    for _ in range(40):
        x, y = rng.randint(-100, W), rng.randint(-100, H)
        w, h = rng.randint(60, 400), rng.randint(60, 300)
        d.ellipse([x, y, x + w, y + h], fill=tuple(rng.randint(0, 255) for _ in range(3)))
    return img.filter(ImageFilter.GaussianBlur(blur))


def menu(rng: random.Random, items: list[str], title: str, fname: str) -> Scene:
    s = Scene(gradient((10, 10, 30), (60, 20, 80)))
    s.centered(90, title, font("impact", 72), (255, 215, 0), stroke=3, stroke_fill=(80, 40, 0))
    f = font(fname, 40)
    for i, item in enumerate(items):
        color = (255, 255, 255) if i else (255, 240, 120)
        s.centered(260 + i * 75, item, f, color)
    return s


def sign(rng: random.Random, words: list[str]) -> Scene:
    s = Scene(noisy_scene(rng, blur=6))
    for i, word in enumerate(words):
        f = font(["bold", "serif", "impact"][i % 3], rng.randint(44, 64))
        tw = int(s.draw.textlength(word, font=f))
        x, y = 80 + i * 400, rng.randint(120, 420)
        s.draw.rectangle(
            [x - 24, y - 18, x + tw + 24, y + 90], fill=(110, 70, 35), outline=(60, 35, 15), width=6
        )
        s.text((x, y), word, f, (250, 235, 200))
    return s


def dialog(rng: random.Random, name: str, lines: list[str]) -> Scene:
    s = Scene(noisy_scene(rng, blur=20))
    s.draw.rounded_rectangle(
        [60, 470, W - 60, H - 30], radius=18, fill=(15, 15, 25), outline=(200, 200, 220), width=3
    )
    s.text((100, 490), name, font("bold", 32), (120, 200, 255))
    for i, line in enumerate(lines):
        s.text((100, 545 + i * 48), line, font("verdana", 30), (240, 240, 240))
    return s


def subtitle(rng: random.Random, lines: list[str]) -> Scene:
    s = Scene(noisy_scene(rng, blur=4))
    f = font("trebuchet", 40)
    for i, line in enumerate(lines):
        s.centered(H - 150 + i * 56, line, f, (255, 255, 255), stroke=3, stroke_fill=(0, 0, 0))
    return s


def main() -> None:
    rng = random.Random(403)
    scenes = {
        "menu_1": menu(
            rng, ["New Game", "Continue", "Options", "Quit"], "ASHFALL CHRONICLES", "sans"
        ),
        "menu_2": menu(rng, ["Inventory", "Skills", "Map", "Save Game"], "PAUSED", "verdana"),
        "menu_3": menu(
            rng, ["Start Mission", "Upgrade Weapons", "Settings"], "SKY RAIDERS", "trebuchet"
        ),
        "sign_1": sign(rng, ["ITEM SHOP", "INN", "Blacksmith"]),
        "sign_2": sign(rng, ["Tavern", "GUILD HALL", "Exit"]),
        "sign_3": sign(rng, ["Potions", "Armory", "Town Square"]),
        "dialog_1": dialog(
            rng, "Old Man", ["It's dangerous to travel alone.", "Take this map with you."]
        ),
        "dialog_2": dialog(
            rng, "Merchant", ["Welcome, adventurer!", "Would you like to buy something?"]
        ),
        "dialog_3": dialog(
            rng,
            "Captain Eldoria",
            ["The bridge to the north has collapsed.", "Find another way through the forest."],
        ),
        "subtitle_1": subtitle(rng, ["I never thought we'd make it this far."]),
        "subtitle_2": subtitle(rng, ["Where were you last night?", "I was at home, I swear."]),
        "subtitle_3": subtitle(rng, ["Get down! They're coming!"]),
    }
    OUT.mkdir(parents=True, exist_ok=True)
    truth = {}
    for name, scene in scenes.items():
        scene.img.save(OUT / f"{name}.png")
        truth[f"{name}.png"] = scene.lines
    (OUT / "ground_truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=2) + "\n")
    print(f"{len(scenes)} images -> {OUT}")


if __name__ == "__main__":
    main()
