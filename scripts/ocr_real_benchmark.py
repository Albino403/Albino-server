"""실제 스크린샷 OCR 재측정 (#7): 처리 시간, 정확도, 신뢰도 기준값, 오인식 사례.

    uv run --group ocr python scripts/ocr_real_benchmark.py
    uv run --group ocr python scripts/ocr_real_benchmark.py --sizes full --dump
    uv run --group ocr python scripts/ocr_real_benchmark.py --sizes 960,1280  # 축소 크기 비교
    uv run --group ocr python scripts/ocr_real_benchmark.py --dir <다른 폴더>
    uv run --group ocr python scripts/ocr_real_benchmark.py --mkldnn both  # oneDNN 끔·켬 (#71)

정답은 <dir>/labels.json (형식은 tests/images/real/README.md). 결과 표는 docs/ocr-poc.md 에 붙인다.
"""

import argparse
import importlib.metadata
import json
import os
import platform
import statistics
import sys
import time
from functools import partial
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import bench_onednn  # noqa: E402
from ocr_eval import Prediction, score, sweep_thresholds  # noqa: E402

from app.services.ocr.paddle import PaddleOcrEngine  # noqa: E402

MODELS = {
    "v6_medium": ("PP-OCRv6_medium_det", "PP-OCRv6_medium_rec"),
    "v6_small": ("PP-OCRv6_small_det", "PP-OCRv6_small_rec"),
    "v6_tiny": ("PP-OCRv6_tiny_det", "PP-OCRv6_tiny_rec"),
}
# full: 원본, half: 긴 변 640 으로 축소 (OCR_MAX_SIDE=640), region: labels 의 region 만 잘라서.
# 숫자를 주면 그 값으로 축소한다 (예: --sizes 960,1280, OCR_MAX_SIDE 후보 비교)
SIZES = ("full", "half", "region")


def max_side(size: str) -> int:
    """입력 이름 → PaddleOcrEngine 의 max_side (0 이면 축소 안 함)."""
    if size == "half":
        return 640
    if size.isdigit():
        return int(size)
    return 0


THRESHOLDS = [0.0, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9]


def environment() -> str:
    def version(pkg: str) -> str:
        try:
            return importlib.metadata.version(pkg)
        except importlib.metadata.PackageNotFoundError:
            return "-"

    cpu = platform.processor() or platform.machine()
    return (
        f"{platform.system()} {platform.release()} · {cpu} · {os.cpu_count()} 코어 · "
        f"Python {platform.python_version()} · paddleocr {version('paddleocr')} · "
        f"paddlepaddle {version('paddlepaddle')}"
    )


def load_cases(folder: Path, size: str):
    """(이름, 종류, 이미지, 정답 문장) 생성. region 은 영역이 적힌 이미지만."""
    labels = json.loads((folder / "labels.json").read_text(encoding="utf-8"))
    for name, label in labels.items():
        path = folder / name
        if not path.exists():
            print(f"  ! {name}: 파일 없음, 건너뜀", file=sys.stderr)
            continue
        img = Image.open(path).convert("RGB")
        if size == "region":
            if "region" not in label:
                continue
            img = img.crop(tuple(label["region"]))
        yield name, label["kind"], img, label["texts"]


def extras(scores: list) -> str:
    """오검출 수. 그중 숫자·기호만인 것을 괄호로 (#7)."""
    total = sum(len(s.extras) for s in scores)
    symbols = sum(s.symbol_extras for s in scores)
    return f"{total} ({symbols})"


def pct(values: list[float]) -> str:
    return f"{statistics.mean(values) * 100:.1f}" if values else "-"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", type=Path, default=ROOT / "tests" / "images" / "real")
    ap.add_argument("--model", default="v6_small", choices=list(MODELS))
    ap.add_argument("--sizes", default=",".join(SIZES))
    ap.add_argument("--runs", type=int, default=3, help="이미지마다 반복 횟수 (중앙값 사용)")
    ap.add_argument("--dump", action="store_true", help="이미지별 오인식·놓침·오검출 출력")
    bench_onednn.add_argument(ap)
    args = ap.parse_args()

    print(f"환경: {environment()}")
    print(f"모델: {args.model} · oneDNN: {args.mkldnn} · 폴더: {args.dir}\n")

    det, rec = MODELS[args.model]
    speed_rows, kind_rows = [], []
    sweep_cases: list[tuple[list[str], list[Prediction]]] = []

    modes = bench_onednn.modes(args.mkldnn)
    for mkldnn, size in [(m, size) for m in modes for size in args.sizes.split(",")]:
        on = bench_onednn.label(mkldnn)
        engine, error = bench_onednn.start(
            partial(
                PaddleOcrEngine,
                det_model=det,
                rec_model=rec,
                max_side=max_side(size),
                enable_mkldnn=mkldnn,
            )
        )
        if engine is None:
            print(f"[{size}, oneDNN {on}] 엔진 실패: {error}\n")
            speed_rows.append(f"| {size} | {on} | 실패: {error} | - | - | - | - | - | - | - |")
            continue

        times, resolutions, by_kind = [], set(), {}
        for name, kind, img, truth in load_cases(args.dir, size):
            runs, lines = [], []
            for _ in range(args.runs):
                start = time.perf_counter()
                lines = engine.recognize(img)
                runs.append((time.perf_counter() - start) * 1000)
            times.append(statistics.median(runs))
            resolutions.add(f"{img.width}×{img.height}")

            # 엔진은 신뢰도로 거르지 않으므로 기준값 비교에 그대로 쓴다
            preds = [Prediction(ln.text, ln.confidence) for ln in lines]
            s = score(truth, preds)
            by_kind.setdefault(kind, []).append(s)
            if size == "full" and mkldnn == modes[0]:  # 같은 화면이 두 번 들어가지 않게
                sweep_cases.append((truth, preds))

            if args.dump:
                print(
                    f"[{size}, oneDNN {on}] {name} "
                    f"({kind}, {img.width}×{img.height}, {times[-1]:.0f}ms)"
                )
                for m in s.matches:
                    if m.pred is None:
                        print(f"   놓침   {m.truth!r}")
                    elif not m.exact:
                        print(
                            f"   오인식 {m.truth!r} → {m.pred.text!r} "
                            f"(신뢰도 {m.pred.confidence:.2f})"
                        )
                for p in s.extras:
                    print(f"   오검출 {p.text!r} (신뢰도 {p.confidence:.2f})")

        if not times:
            print(f"[{size}, oneDNN {on}] 측정할 이미지 없음\n")
            continue
        scores = [s for ss in by_kind.values() for s in ss]
        speed_rows.append(
            f"| {size} | {on} | {', '.join(sorted(resolutions))} | {len(times)} "
            f"| {statistics.median(times):.0f} | {max(times):.0f} "
            f"| {sum(s.exact for s in scores)}/{sum(s.lines for s in scores)} "
            f"| {pct([a for s in scores for a in s.char_acc])} "
            f"| {sum(s.lines - s.found for s in scores)} | {extras(scores)} |"
        )
        for kind, ss in sorted(by_kind.items()):
            kind_rows.append(
                f"| {size} | {on} | {kind} | {len(ss)} "
                f"| {sum(s.exact for s in ss)}/{sum(s.lines for s in ss)} "
                f"| {pct([a for s in ss for a in s.char_acc])} "
                f"| {sum(s.lines - s.found for s in ss)} | {extras(ss)} |"
            )

    print("\n### 처리 시간·정확도\n")
    print(
        "| 입력 | oneDNN | 해상도 | 장수 | 프레임당 ms (중앙값) | 최대 ms "
        "| 문장 완전 일치 | 문자 정확도 % | 놓침 | 오검출 (숫자·기호만) |"
    )
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    print("\n".join(speed_rows))

    print("\n### 종류별\n")
    print(
        "| 입력 | oneDNN | 종류 | 장수 | 문장 완전 일치 | 문자 정확도 % | 놓침 "
        "| 오검출 (숫자·기호만) |"
    )
    print("| --- | --- | --- | --- | --- | --- | --- | --- |")
    print("\n".join(kind_rows))

    if sweep_cases:
        print("\n### 신뢰도 기준값 (full 기준, OCR_MIN_CONFIDENCE)\n")
        print("| 기준값 | 찾은 문장 | 완전 일치 | 기준값 때문에 잃은 문장 | 오검출 |")
        print("| --- | --- | --- | --- | --- |")
        for r in sweep_thresholds(sweep_cases, THRESHOLDS):
            print(
                f"| {r.threshold:.1f} | {r.found}/{r.lines} | {r.exact} "
                f"| {r.dropped} | {r.extras} |"
            )


if __name__ == "__main__":
    main()
