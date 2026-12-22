"""OCR PoC 벤치마크: 모델 x 입력 크기별 정확도와 처리 시간.

    uv run --group ocr python scripts/ocr_benchmark.py
    uv run --group ocr python scripts/ocr_benchmark.py --models v6_small --sizes full,half
    uv run --group ocr python scripts/ocr_benchmark.py --models v6_small --mkldnn both

정답은 tests/images/ground_truth.json (scripts/make_test_images.py 로 생성).
"""

import argparse
import json
import statistics
import sys
import time
from functools import partial
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import bench_onednn  # noqa: E402  (scripts/ 의 같은 폴더)

from app.services.ocr.base import OcrLine  # noqa: E402
from app.services.ocr.paddle import PaddleOcrEngine  # noqa: E402

IMAGES = ROOT / "tests" / "images"

MODELS = {
    "v6_medium": ("PP-OCRv6_medium_det", "PP-OCRv6_medium_rec"),
    "v6_small": ("PP-OCRv6_small_det", "PP-OCRv6_small_rec"),
    "v6_tiny": ("PP-OCRv6_tiny_det", "PP-OCRv6_tiny_rec"),
    "v5_mobile": ("PP-OCRv5_mobile_det", "PP-OCRv5_mobile_rec"),
}

# 영역 캡처(CAP-04) 흉내: 대화창·자막 부분만 잘라서 보낸다
REGIONS = {"dialog": (60, 470, 1220, 690), "subtitle": (0, 520, 1280, 720)}


def levenshtein(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def iou(a: dict, b: tuple[int, int, int, int]) -> float:
    ax0, ay0, ax1, ay1 = a["x"], a["y"], a["x"] + a["width"], a["y"] + a["height"]
    bx0, by0, bx1, by1 = b[0], b[1], b[0] + b[2], b[1] + b[3]
    inter = max(0, min(ax1, bx1) - max(ax0, bx0)) * max(0, min(ay1, by1) - max(ay0, by0))
    union = a["width"] * a["height"] + b[2] * b[3] - inter
    return inter / union if union else 0.0


def score(truth: list[dict], preds: list[OcrLine]) -> dict:
    exact, char_acc, ious, used = 0, [], [], set()
    for gt in truth:
        best = max(range(len(preds)), key=lambda i: iou(gt["bbox"], preds[i].bbox), default=None)
        if best is None or iou(gt["bbox"], preds[best].bbox) < 0.3:
            char_acc.append(0.0)
            continue
        used.add(best)
        p = preds[best]
        ious.append(iou(gt["bbox"], p.bbox))
        dist = levenshtein(gt["text"], p.text)
        char_acc.append(max(0.0, 1 - dist / len(gt["text"])))
        exact += gt["text"] == p.text
    return {
        "lines": len(truth),
        "exact": exact,
        "char_acc": char_acc,
        "ious": ious,
        "extra": len(preds) - len(used),
    }


def cases(size: str, truth_all: dict):
    """(이미지 이름, PIL 이미지, 해당 이미지 기준 정답) 생성."""
    for name, truth in truth_all.items():
        img = Image.open(IMAGES / name).convert("RGB")
        if size != "region":
            yield name, img, truth
            continue
        kind = name.split("_")[0]
        if kind not in REGIONS:
            continue
        x0, y0, x1, y1 = REGIONS[kind]
        shifted = [
            {**t, "bbox": {**t["bbox"], "x": t["bbox"]["x"] - x0, "y": t["bbox"]["y"] - y0}}
            for t in truth
        ]
        yield name, img.crop((x0, y0, x1, y1)), shifted


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", default=",".join(MODELS))
    ap.add_argument("--sizes", default="full,half,region")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--verbose", action="store_true")
    bench_onednn.add_argument(ap)
    args = ap.parse_args()

    truth_all = json.loads((IMAGES / "ground_truth.json").read_text())
    rows = []
    conditions = [
        (mkldnn, model, size)
        for mkldnn in bench_onednn.modes(args.mkldnn)
        for model in args.models.split(",")
        for size in args.sizes.split(",")
    ]
    for mkldnn, model, size in conditions:
        det, rec = MODELS[model]
        max_side = 640 if size == "half" else 0
        t0 = time.perf_counter()
        engine, error = bench_onednn.start(
            partial(
                PaddleOcrEngine,
                det_model=det,
                rec_model=rec,
                max_side=max_side,
                enable_mkldnn=mkldnn,
            )
        )
        load_s = time.perf_counter() - t0  # 모델 읽기 + 워밍업
        if engine is None:
            rows.append({"model": model, "size": size, "mkldnn": mkldnn, "error": error})
            print(json.dumps(rows[-1], ensure_ascii=False), flush=True)
            continue

        times, total = [], {"lines": 0, "exact": 0, "char_acc": [], "ious": [], "extra": 0}
        for name, img, truth in cases(size, truth_all):
            runs = []
            for _ in range(args.runs):
                start = time.perf_counter()
                preds = engine.recognize(img)
                runs.append((time.perf_counter() - start) * 1000)
            times.append(statistics.median(runs))
            s = score(truth, preds)
            for k in ("lines", "exact", "extra"):
                total[k] += s[k]
            total["char_acc"] += s["char_acc"]
            total["ious"] += s["ious"]
            if args.verbose:
                print(f"  [{model}/{size}] {name}: {[p.text for p in preds]}")

        row = {
            "model": model,
            "size": size,
            "mkldnn": mkldnn,
            "load_s": round(load_s, 1),
            "ms_median": round(statistics.median(times)),
            "ms_max": round(max(times)),
            "exact": f"{total['exact']}/{total['lines']}",
            "char_acc": round(statistics.mean(total["char_acc"]) * 100, 1),
            "iou": round(statistics.mean(total["ious"]), 2) if total["ious"] else 0,
            "extra": total["extra"],
        }
        rows.append(row)
        print(json.dumps(row), flush=True)

    print(
        "\n| 모델 | 입력 | oneDNN | 프레임당 ms (중앙값) | 최대 ms "
        "| 문장 완전 일치 | 문자 정확도 % | bbox IoU | 오검출 |"
    )
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for r in rows:
        head = f"| {r['model']} | {r['size']} | {bench_onednn.label(r['mkldnn'])} "
        if "error" in r:
            print(head + f"| 실패: {r['error']} | - | - | - | - | - |")
            continue
        print(
            head + f"| {r['ms_median']} | {r['ms_max']} | {r['exact']} "
            f"| {r['char_acc']} | {r['iou']} | {r['extra']} |"
        )


if __name__ == "__main__":
    main()
