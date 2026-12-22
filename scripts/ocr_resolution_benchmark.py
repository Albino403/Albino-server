"""고해상도 캡처에서 OCR 축소 크기(OCR_MAX_SIDE) 비교 (#65). 결과는 docs/ocr-poc.md 에 기록한다.

실제 앱은 720p 보다 큰 창(1080p·1440p·4K)을 보낼 수 있다. 큰 화면을 긴 변 640px 로 줄이면
화면 비율에 맞춰 커지는 글자(대화창·자막)는 괜찮지만, 크기가 고정된 작은 UI 글자
(HUD, 메뉴 항목, 14~20px)는 너무 작아져 사라질 수 있다.
해상도 x 축소 크기마다 두 종류 글자의 정확도와 처리 시간을 잰다.

이미지는 메모리에서만 만들고 저장하지 않는다.

    uv run --group ocr python scripts/ocr_resolution_benchmark.py
    uv run --group ocr python scripts/ocr_resolution_benchmark.py \
        --resolutions 1080p,4k --max-sides 640,0
    uv run --group ocr python scripts/ocr_resolution_benchmark.py --max-sides 640 --mkldnn both
"""

import argparse
import statistics
import sys
import time
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import bench_onednn  # noqa: E402

from app.services.ocr.scaling import shrink_scale  # noqa: E402

RESOLUTIONS = {
    "720p": (1280, 720),
    "1080p": (1920, 1080),
    "1440p": (2560, 1440),
    "4k": (3840, 2160),
}
MAX_SIDES = [640, 960, 1280, 0]

FONTS = {
    "sans": ["/System/Library/Fonts/Supplemental/Arial.ttf", "C:/Windows/Fonts/arial.ttf"],
    "bold": ["/System/Library/Fonts/Supplemental/Arial Bold.ttf", "C:/Windows/Fonts/arialbd.ttf"],
}
# Linux(도커 등)에서 돌릴 때 대신 쓸 글꼴
FALLBACK_FONTS = {
    "sans": ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"],
    "bold": ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"],
}

# 화면 크기에 맞춰 커지는 글자: 1080p 기준 px. 대화창·자막은 보통 해상도에 비례한다
SCALED_LINES = [
    ("bold", 40, "Welcome back, traveler."),
    ("sans", 36, "The bridge to the north has collapsed."),
]
# 크기가 고정된 작은 UI 글자 (해상도와 상관없이 같은 px)
SMALL_LINES = [
    ("sans", 14, "Press E to interact"),
    ("sans", 16, "Quest: Find the missing key"),
    ("bold", 18, "Inventory"),
    ("sans", 20, "Settings and Options"),
]


@dataclass
class Scene:
    name: str
    image: Image.Image
    scaled: list[dict]  # 해상도 비례 글자 정답 (text, bbox)
    small: list[dict]  # 고정 크기 작은 글자 정답


def font(kind: str, size: int) -> ImageFont.FreeTypeFont:
    for path in FONTS[kind] + FALLBACK_FONTS[kind]:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    sys.exit(f"글꼴을 찾을 수 없음: {kind}")


def make_scene(name: str, width: int, height: int) -> Scene:
    """게임 화면 흉내: 아래쪽 대화창(비례 글자) + 왼쪽 위 HUD·오른쪽 메뉴(작은 고정 글자)."""
    img = Image.new("RGB", (width, height), (34, 52, 70))
    draw = ImageDraw.Draw(img)
    k = height / 1080  # 1080p 기준 배율

    def put(xy, kind, size, text, fill) -> dict:
        f = font(kind, size)
        draw.text(xy, text, font=f, fill=fill)
        x0, y0, x1, y1 = draw.textbbox(xy, text, font=f)
        return {"text": text, "bbox": {"x": x0, "y": y0, "width": x1 - x0, "height": y1 - y0}}

    # 대화창
    box_top = round(height * 0.72)
    draw.rectangle(
        (round(width * 0.05), box_top, round(width * 0.95), round(height * 0.95)), fill=(12, 12, 20)
    )
    scaled = []
    y = box_top + round(30 * k)
    for kind, base, text in SCALED_LINES:
        size = max(8, round(base * k))
        scaled.append(put((round(width * 0.08), y), kind, size, text, (240, 240, 240)))
        y += round(size * 1.6)

    # 작은 UI 글자: 왼쪽 위 HUD 두 줄, 오른쪽 위 메뉴 두 줄
    small = []
    for i, (kind, size, text) in enumerate(SMALL_LINES):
        x = 24 if i < 2 else width - 320
        y = 24 + (i % 2) * (size + 18)
        small.append(put((x, y), kind, size, text, (230, 230, 200)))
    return Scene(name, img, scaled, small)


def shrunk_px(px: int, width: int, height: int, max_side: int, min_scale: float = 0.0) -> float:
    """축소 후 글자 높이(px). OCR 이 실제로 보는 크기다."""
    return px * shrink_scale((width, height), max_side, min_scale)


def run(
    resolutions: list[str],
    max_sides: list[int],
    runs: int,
    min_scale: float = 0.0,
    mkldnn_modes: list[bool] | None = None,
) -> list[dict]:
    # PaddleOCR(--group ocr)가 필요한 것은 실행할 때만 가져온다 (화면 만들기는 테스트에서 쓴다)
    from ocr_benchmark import score  # scripts/ 의 같은 폴더

    from app.services.ocr.paddle import PaddleOcrEngine

    rows = []
    for mkldnn, max_side in [(m, s) for m in mkldnn_modes or [False] for s in max_sides]:
        engine, error = bench_onednn.start(
            partial(PaddleOcrEngine, max_side=max_side, min_scale=min_scale, enable_mkldnn=mkldnn)
        )
        if engine is None:
            rows.append({"max_side": max_side, "mkldnn": mkldnn, "error": error})
            print(f"  {rows[-1]}", flush=True)
            continue
        for res in resolutions:
            w, h = RESOLUTIONS[res]
            scene = make_scene(res, w, h)
            times = []
            for _ in range(runs):
                start = time.perf_counter()
                preds = engine.recognize(scene.image)
                times.append((time.perf_counter() - start) * 1000)
            big, small = score(scene.scaled, preds), score(scene.small, preds)
            rows.append(
                {
                    "resolution": f"{res} ({w}x{h})",
                    "max_side": (max_side or "원본")
                    if not min_scale
                    else f"{max_side}, 하한 {min_scale}",
                    "mkldnn": mkldnn,
                    "ms": round(statistics.median(times)),
                    "scaled": f"{big['exact']}/{big['lines']}",
                    "small": f"{small['exact']}/{small['lines']}",
                    "small_char": round(statistics.mean(small["char_acc"]) * 100, 1),
                    "min_px": round(
                        shrunk_px(min(s for _, s, _ in SMALL_LINES), w, h, max_side, min_scale), 1
                    ),
                }
            )
            print(f"  {rows[-1]}", flush=True)
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--resolutions", default=",".join(RESOLUTIONS))
    ap.add_argument("--max-sides", default=",".join(str(m) for m in MAX_SIDES))
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--min-scale", type=float, default=0.0, help="OCR_MIN_SCALE (0 = 끔)")
    bench_onednn.add_argument(ap)
    args = ap.parse_args()
    rows = run(
        args.resolutions.split(","),
        [int(m) for m in args.max_sides.split(",")],
        args.runs,
        args.min_scale,
        bench_onednn.modes(args.mkldnn),
    )
    print(
        "\n| 해상도 | OCR_MAX_SIDE | oneDNN | ms (중앙값) | 비례 글자 일치 | 작은 글자 일치 "
        "| 작은 글자 문자 정확도 % | 가장 작은 글자 축소 후 px |"
    )
    print("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for r in rows:
        on = bench_onednn.label(r["mkldnn"])
        if "error" in r:
            print(f"| - | {r['max_side']} | {on} | 실패: {r['error']} | - | - | - | - |")
            continue
        print(
            f"| {r['resolution']} | {r['max_side']} | {on} | {r['ms']} | {r['scaled']} "
            f"| {r['small']} | {r['small_char']} | {r['min_px']} |"
        )


if __name__ == "__main__":
    main()
