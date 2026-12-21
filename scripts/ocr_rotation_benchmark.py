"""기울어진·뒤집힌 글자 인식 비교 (#17, OCR-08). 결과는 docs/ocr-poc.md 에 기록한다.

1) 회전 이미지: 게임 간판·메뉴 문구를 여러 각도로 돌려 그린 합성 이미지(메모리에서만 생성)로
   글자 방향 판별(use_textline_orientation) 끔/켬의 정확도·각도 오차·처리 시간을 비교한다.
2) 회귀 확인: 기존 테스트 이미지 12장(tests/images)에서 켰을 때 정확도·속도가 떨어지지 않는지.

    uv run --group ocr python scripts/ocr_rotation_benchmark.py
"""

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.services.ocr.paddle import PaddleOcrEngine  # noqa: E402

IMAGES = ROOT / "tests" / "images"
PHRASES = ["ITEM SHOP OPEN", "Blacksmith", "DANGER ZONE", "Press Start", "Village Inn"]
ANGLES = [0, 5, 15, 30, 45, 60, 90, -90, 135, 180]
FONTS = [
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
]


def font(size: int) -> ImageFont.FreeTypeFont:
    for path in FONTS:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    sys.exit("Arial Bold 글꼴이 필요하다")


def levenshtein(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def rotated_scene(text: str, angle: int) -> Image.Image:
    """글자를 angle 도(시계 방향 +) 돌려 화면 가운데에 그린 1280x720 이미지."""
    f = font(44)
    probe = ImageDraw.Draw(Image.new("L", (1, 1)))
    x0, y0, x1, y1 = probe.textbbox((0, 0), text, font=f)
    layer = Image.new("RGBA", (x1 - x0 + 30, y1 - y0 + 30), (0, 0, 0, 0))
    ImageDraw.Draw(layer).text((15 - x0, 15 - y0), text, font=f, fill="white")
    layer = layer.rotate(-angle, expand=True, resample=Image.Resampling.BICUBIC)  # PIL 은 반시계 +
    bg = Image.new("RGB", (1280, 720), (40, 60, 90))
    bg.paste(layer, ((1280 - layer.width) // 2, (720 - layer.height) // 2), layer)
    return bg


def angle_error(a: float, b: float) -> float:
    d = abs(a - b) % 360
    return min(d, 360 - d)


def timed(engine: PaddleOcrEngine, img: Image.Image, runs: int):
    times, lines = [], []
    for _ in range(runs):
        t = time.perf_counter()
        lines = engine.recognize(img)
        times.append(time.perf_counter() - t)
    return statistics.median(times), lines


def rotation(engine: PaddleOcrEngine, runs: int) -> dict[int, dict]:
    by_angle = {}
    for angle in ANGLES:
        exact, acc, errs, times = 0, [], [], []
        for text in PHRASES:
            t, lines = timed(engine, rotated_scene(text, angle), runs)
            times.append(t)
            best = min(lines, key=lambda ln: levenshtein(ln.text, text), default=None)
            got = best.text if best else ""
            exact += got == text
            acc.append(max(0.0, 1 - levenshtein(got, text) / len(text)))
            if best:
                errs.append(angle_error(best.angle, angle))
        by_angle[angle] = {
            "exact": exact,
            "acc": statistics.mean(acc) * 100,
            "angle_err": statistics.median(errs) if errs else None,
            "ms": statistics.median(times) * 1000,
        }
    return by_angle


def regression(engine: PaddleOcrEngine, runs: int) -> dict:
    truth_all = json.loads((IMAGES / "ground_truth.json").read_text())
    exact, total, times = 0, 0, []
    for name, truth in truth_all.items():
        t, lines = timed(engine, Image.open(IMAGES / name).convert("RGB"), runs)
        times.append(t)
        got = {ln.text for ln in lines}
        exact += sum(gt["text"] in got for gt in truth)
        total += len(truth)
    return {"exact": exact, "total": total, "ms": statistics.median(times) * 1000}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=3)
    args = ap.parse_args()

    results = {}
    for orientation in (False, True):
        engine = PaddleOcrEngine(textline_orientation=orientation)
        engine.recognize(rotated_scene("warm up", 0))
        results[orientation] = (rotation(engine, args.runs), regression(engine, args.runs))

    n = len(PHRASES)
    print(f"\n## 회전 이미지 ({n}문구 x {len(ANGLES)}각도, 중앙값 {args.runs}회)\n")
    print(
        "| 각도 | 끔: 일치 | 끔: 문자 정확도 | 켬: 일치 | 켬: 문자 정확도 "
        "| 켬: 각도 오차 | 끔 ms | 켬 ms |"
    )
    print("| --- | --- | --- | --- | --- | --- | --- | --- |")
    for angle in ANGLES:
        off, on = results[False][0][angle], results[True][0][angle]
        err = "-" if on["angle_err"] is None else f"{on['angle_err']:.1f}°"
        print(
            f"| {angle}° | {off['exact']}/{n} | {off['acc']:.0f}% | {on['exact']}/{n} "
            f"| {on['acc']:.0f}% | {err} | {off['ms']:.0f} | {on['ms']:.0f} |"
        )
    print("\n## 기존 테스트 이미지 12장 (회귀 확인)\n")
    print("| 방향 판별 | 문장 완전 일치 | 프레임당 ms (중앙값) |")
    print("| --- | --- | --- |")
    for orientation in (False, True):
        r = results[orientation][1]
        label = "켬" if orientation else "끔"
        print(f"| {label} | {r['exact']}/{r['total']} | {r['ms']:.0f} |")


if __name__ == "__main__":
    main()
