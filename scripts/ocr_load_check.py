"""시연 노트북 OCR 점검 (#106): 글자 줄 수별 인식 시간을 재고 3초 목표(NFR-01)에 드는지 판정한다.

OCR 시간은 화면 크기보다 글자 줄 수에 비례한다. 게임 메뉴(몇 줄)는 빨라도 글자가 많은 창은
몇 배 느리고, 노트북(Apple Silicon / x86 / GPU)에 따라서도 크게 달라진다.
어떤 노트북이든 이 스크립트 하나로 "이 노트북에서 몇 줄까지 3초 안에 되는지"를 바로 본다.

- 서버 설정(.env·환경변수의 OCR_* 값)을 그대로 읽어 같은 엔진으로 잰다.
- 이미지는 메모리에서 만든 합성 화면이고 저장하지 않는다. 외부 API 는 부르지 않는다.
- 결과는 마크다운 표로 출력한다. 측정 문서(docs/ocr-poc.md)에 붙여 넣는다.

    uv run --group ocr python scripts/ocr_load_check.py
    uv run --group ocr python scripts/ocr_load_check.py --size 2560x1600 --runs 5
    uv run --group ocr python scripts/ocr_load_check.py --compare-orientation  # 방향 판별 끔과 비교
    uv run --group ocr python scripts/ocr_load_check.py --compare-batch  # 인식 배치 1 과 6 비교
    uv run --group ocr python scripts/ocr_load_check.py --partial 3  # 3줄만 바뀐 화면 (#111)
    uv run --group ocr python scripts/ocr_load_check.py --mkldnn both  # x86: oneDNN 비교 (#71)
"""

import argparse
import math
import os
import platform
import random
import re
import statistics
import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

import bench_onednn  # noqa: E402

from app.core.config import APP_CLIENT_TIMEOUT_SECONDS  # noqa: E402

LINE_COUNTS = [5, 20, 40, 60]
# 3초(NFR-01) 중 OCR 몫. 번역(최대 1.5초, 보통 0.5초 안팎)과 네트워크·디코딩 몫으로 1초를 남긴다
OCR_TARGET_SECONDS = 2.0
# 앱은 12초 안에 응답이 없으면 포기한다 (Albino-client network_timeout, 서버 설정과 같은 값)
APP_TIMEOUT_SECONDS = APP_CLIENT_TIMEOUT_SECONDS
# 번역 제한 (TRANSLATION_DEADLINE_SECONDS 기본값). 앱 한도에서 이만큼은 번역 몫이다
TRANSLATION_DEADLINE_SECONDS = 1.5
# PaddleOCR 의 인식 배치 크기 기본값. 서버 기본(1)과 비교할 때 쓴다 (#106)
PADDLE_DEFAULT_REC_BATCH = 6

# 게임 UI·대화에 나올 만한 짧은 문장 재료. 줄마다 다른 문장이 되게 섞는다
WORDS = (
    "quest inventory captain village forest dragon potion shield sword castle merchant "
    "journey return continue options settings save load map gold silver ancient tower "
    "bridge river mountain north south east west guard king queen knight hidden door key"
).split()


@dataclass
class Screen:
    lines: int
    image: Image.Image
    texts: list[str]


@dataclass
class Row:
    label: str  # 조건 이름 (현재 설정, 줄 방향 판별 끔 등)
    lines: int
    seconds: float  # 중앙값
    found: int  # 인식한 줄 수
    accuracy: float  # 정답 줄 중 그대로 읽은 비율


def make_screen(width: int, height: int, lines: int, seed: int = 0, changed: int = 0) -> Screen:
    """글자 줄이 lines 개인 합성 화면. 줄이 많으면 여러 단으로 나눈다.

    글자 크기는 1080p 기준 30px 를 해상도에 맞춰 키운다 (대화창·창 글자는 화면에 비례).
    changed: 마지막 몇 줄만 다른 문장으로 바꾼 화면 (대사만 바뀐 게임 화면 흉내, #111).
             나머지 줄은 changed=0 인 화면과 글자·위치가 같다.
    """
    rng = random.Random(seed * 1000 + lines)
    alt = random.Random(seed * 1000 + lines + 7)
    k = height / 1080
    size = max(12, round(30 * k))
    gap = round(size * 1.5)
    font = ImageFont.load_default(size=size)
    margin = round(40 * k)
    per_column = max(1, (height - 2 * margin) // gap)
    columns = -(-lines // per_column)  # 올림
    column_width = (width - 2 * margin) // columns

    img = Image.new("RGB", (width, height), (24, 28, 36))
    draw = ImageDraw.Draw(img)
    texts: list[str] = []
    used: set[str] = set()
    for i in range(lines):
        # 바꾸는 줄은 마지막 줄들이라 앞 줄의 문장 뽑기 순서는 changed=0 과 같다
        pick = rng if i < lines - changed else alt
        while True:
            text = " ".join(pick.choice(WORDS) for _ in range(pick.randint(3, 5))).capitalize()
            # 단 너비를 넘으면 줄인다 (줄끼리 겹치면 정답이 흐려진다)
            while draw.textlength(text, font=font) > column_width - margin and " " in text:
                text = text.rsplit(" ", 1)[0]
            if text not in used:
                break
        used.add(text)
        col, row = divmod(i, per_column)
        draw.text((margin + col * column_width, margin + row * gap), text, font=font, fill="white")
        texts.append(text)
    return Screen(lines, img, texts)


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def accuracy(found: Sequence[str], truth: Sequence[str]) -> float:
    """정답 줄 중 인식 결과에 그대로 있는 비율 (대소문자·공백 차이는 무시)."""
    if not truth:
        return 1.0
    got = {normalize(t) for t in found}
    return sum(normalize(t) in got for t in truth) / len(truth)


def usable_limit(ocr_timeout: float) -> float:
    """OCR 이 이보다 오래 걸리면 결과가 앱에 닿지 못한다.

    서버 제한(OCR_TIMEOUT_SECONDS)과 (앱 한도 - 번역 몫) 중 작은 쪽.
    """
    return min(ocr_timeout, APP_TIMEOUT_SECONDS - TRANSLATION_DEADLINE_SECONDS)


def judge(seconds: float, ocr_timeout: float) -> str:
    """✅ 3초 목표 안 / ⚠️ 느리지만 화면에는 뜸 / ❌ 시간 초과로 실패."""
    if seconds <= OCR_TARGET_SECONDS:
        return "✅"
    if seconds <= usable_limit(ocr_timeout):
        return "⚠️"
    return "❌"


def fit_per_line(points: Sequence[tuple[int, float]]) -> tuple[float, float]:
    """(줄 수, 초) 들에 직선을 맞춘다 → (기본 시간, 줄당 시간). 점이 하나면 줄당 시간만."""
    if len(points) == 1:
        n, s = points[0]
        return 0.0, s / max(n, 1)
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    mx, my = statistics.fmean(xs), statistics.fmean(ys)
    var = sum((x - mx) ** 2 for x in xs)
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys, strict=True)) / var if var else 0.0
    return my - slope * mx, slope


def suggested_timeout(seconds: float) -> int | None:
    """이 OCR 시간이 화면에 뜨게 할 OCR_TIMEOUT_SECONDS (정수 초). 앱 한도 안에서 안 되면 None.

    여유 30% 를 두되, 번역 몫을 더해도 앱 한도(12초)를 넘지 않게 자른다.
    """
    ceiling = math.floor(APP_TIMEOUT_SECONDS - TRANSLATION_DEADLINE_SECONDS)
    suggested = min(math.ceil(seconds * 1.3), ceiling)
    return suggested if suggested >= seconds else None


def max_lines_within(base: float, per_line: float, limit: float) -> int:
    """limit 초 안에 인식할 수 있는 최대 줄 수 (어림)."""
    if per_line <= 0:
        return 10_000
    # 부동소수 오차로 17.999… 가 17 이 되지 않게 아주 작은 값을 더한다
    return max(0, int((limit - base) / per_line + 1e-9))


def power_source() -> str:
    """전원 연결 여부. 배터리면 노트북 CPU 가 느려진다. 모르면 '확인 필요'."""
    try:
        if sys.platform == "darwin":
            out = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True, timeout=3)
            if "AC Power" in out.stdout:
                return "전원 연결"
            if "Battery Power" in out.stdout:
                return "배터리 (느려질 수 있음)"
        elif sys.platform == "win32":
            ps = "(Get-CimInstance Win32_Battery).BatteryStatus"
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps],
                capture_output=True,
                text=True,
                timeout=5,
            )
            status = out.stdout.strip()
            if status == "":
                return "배터리 없음 (데스크톱)"
            # 2 = AC 전원, 1 = 배터리 사용 중
            return "전원 연결" if status == "2" else "배터리 (느려질 수 있음)"
    except (OSError, subprocess.SubprocessError):
        pass
    return "확인 필요"


def cpu_name() -> str:
    try:
        if sys.platform == "darwin":
            out = subprocess.run(
                ["sysctl", "-n", "machdep.cpu.brand_string"],
                capture_output=True,
                text=True,
                timeout=3,
            )
            if out.stdout.strip():
                return out.stdout.strip()
        elif sys.platform == "win32":
            ps = "(Get-CimInstance Win32_Processor).Name"
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if out.stdout.strip():
                return out.stdout.strip().splitlines()[0]
    except (OSError, subprocess.SubprocessError):
        pass
    return platform.processor() or platform.machine()


def machine_info() -> dict[str, str]:
    return {
        "운영체제": f"{platform.system()} {platform.release()}",
        "CPU": cpu_name(),
        "구조": platform.machine(),
        "논리 코어": str(os.cpu_count() or "?"),
        "전원": power_source(),
    }


def is_x86(machine: str) -> bool:
    return machine.lower() in {"x86_64", "amd64", "i386", "i686"}


def compare_batch(batch: int) -> int:
    """--compare-batch 로 함께 잴 배치 크기. 서버 기본 1 이면 PaddleOCR 기본 6, 아니면 1."""
    return 1 if batch != 1 else PADDLE_DEFAULT_REC_BATCH


def recommendations(
    machine: str,
    power: str,
    mkldnn: bool,
    orientation: bool,
    ocr_timeout: float,
    rows: Sequence[Row],
    batch: int | None = None,
) -> list[str]:
    """측정 결과로 할 일을 고른다. rows 는 '현재 설정' 조건만.

    batch: 현재 OCR_REC_BATCH_SIZE. --compare-batch 로 이미 비교했으면 None.
    """
    recs: list[str] = []
    if not rows:
        return recs
    base, per_line = fit_per_line([(r.lines, r.seconds) for r in rows])
    ok_lines = max_lines_within(base, per_line, OCR_TARGET_SECONDS)
    usable_lines = max_lines_within(base, per_line, usable_limit(ocr_timeout))
    recs.append(
        f"이 노트북은 약 {ok_lines}줄까지 3초 목표 안(OCR {OCR_TARGET_SECONDS:g}초), "
        f"약 {usable_lines}줄까지 화면에 뜬다 (줄당 {per_line:.2f}초, 기본 {base:.2f}초)."
    )
    worst = max(rows, key=lambda r: r.lines)
    if judge(worst.seconds, ocr_timeout) == "❌":
        suggested = suggested_timeout(worst.seconds)
        if suggested is not None:
            recs.append(
                f"{worst.lines}줄 화면이 OCR 제한 {ocr_timeout:g}초를 넘는다. "
                f"OCR_TIMEOUT_SECONDS={suggested} 로 올리면 느리지만 화면에는 뜬다."
            )
        else:
            recs.append(
                f"{worst.lines}줄 화면은 앱 한도({APP_TIMEOUT_SECONDS:g}초)를 넘어 "
                "제한을 올려도 안 된다. 시연은 글자가 적은 화면이나 앱의 선택 영역 번역으로 한다."
            )
    if all(judge(r.seconds, ocr_timeout) == "✅" for r in rows):
        recs.append("모든 줄 수가 3초 목표 안이다. 설정을 바꿀 필요 없다.")
    if orientation:
        recs.append(
            "--compare-orientation 으로 줄 방향 판별을 끈 속도·정확도를 비교해 본다 "
            "(끄면 뒤집힌 글자를 못 읽는다, OCR-08)."
        )
    if batch is not None and batch != 1:
        recs.append(
            f"OCR_REC_BATCH_SIZE={batch} 다. Apple Silicon 에서는 1 이 2배 이상 빨랐다. "
            "--compare-batch 로 비교해 본다 (#106)."
        )
    elif batch == 1 and is_x86(machine):
        recs.append(
            "x86 에서 인식 배치 크기 효과는 아직 재지 않았다. "
            "--compare-batch 로 PaddleOCR 기본(6)과 비교해 빠른 쪽을 OCR_REC_BATCH_SIZE 로 둔다."
        )
    if is_x86(machine) and not mkldnn:
        recs.append(
            "x86 CPU 다. --mkldnn both 로 oneDNN 가속을 비교해 본다. "
            "켜서 오류 없이 빨라지면 OCR_ENABLE_MKLDNN=true (#71)."
        )
    if "배터리" in power:
        recs.append("배터리로 쟀다. 시연 때처럼 전원을 연결하고 다시 잰다.")
    return recs


def measure(
    label: str,
    recognize: Callable[[Image.Image], list],
    screens: Sequence[Screen],
    runs: int,
    on_row: Callable[[Row], None] | None = None,
) -> list[Row]:
    rows = []
    for screen in screens:
        times, out = [], []
        for _ in range(runs):
            start = time.perf_counter()
            out = recognize(screen.image)
            times.append(time.perf_counter() - start)
        texts = [line.text for line in out]
        row = Row(
            label, screen.lines, statistics.median(times), len(texts), accuracy(texts, screen.texts)
        )
        rows.append(row)
        if on_row:
            on_row(row)
    return rows


def measure_partial(
    engine,
    width: int,
    height: int,
    line_counts: Sequence[int],
    changed: int,
    runs: int,
    max_area: float,
    on_row: Callable[[Row], None] | None = None,
) -> list[Row]:
    """마지막 changed 줄만 바뀐 화면을 화면 전체 OCR 과 바뀐 영역만 OCR 로 잰다 (#111).

    서버와 같은 순서다: 축소 이미지 비교 → 영역만 잘라 읽기 → 영역 밖 직전 문장 유지.
    시간에는 비교 시간도 들어간다.
    """
    from app.services.ocr.partial import (
        changed_regions,
        inside_any,
        make_thumbnail,
        recognize_regions,
    )

    rows: list[Row] = []
    for lines in line_counts:
        changed_here = min(changed, lines)
        before = make_screen(width, height, lines)
        after = make_screen(width, height, lines, changed=changed_here)
        previous = engine.recognize(before.image)
        previous_thumb = make_thumbnail(before.image)

        def partial_ocr(image, previous=previous, previous_thumb=previous_thumb):
            thumb = make_thumbnail(image)
            boxes = [line.bbox for line in previous]
            regions = changed_regions(previous_thumb, thumb, boxes, max_area)
            if regions is None:
                return engine.recognize(image)
            kept = [line for line in previous if not inside_any(line.bbox, regions)]
            return kept + recognize_regions(engine, image, regions)

        screen = Screen(lines, after.image, after.texts)
        suffix = f"({changed_here}줄 바뀜)"
        rows += measure(f"화면 전체 {suffix}", engine.recognize, [screen], runs, on_row)
        rows += measure(f"바뀐 영역만 {suffix}", partial_ocr, [screen], runs, on_row)
    return rows


def render(
    info: dict[str, str],
    config: dict[str, str],
    rows: Sequence[Row],
    ocr_timeout: float,
    recs: Sequence[str],
) -> str:
    out = ["## OCR 점검 결과 (scripts/ocr_load_check.py, #106)", ""]
    out += ["| 항목 | 값 |", "| --- | --- |"]
    out += [f"| {k} | {v} |" for k, v in {**info, **config}.items()]
    out += [
        "",
        f"판정: ✅ OCR {OCR_TARGET_SECONDS:g}초 이하(3초 목표 안) · "
        f"⚠️ {usable_limit(ocr_timeout):g}초 이하(느리지만 뜸) · ❌ 그보다 느림(시간 초과)",
        "",
    ]
    out += [
        "| 조건 | 글자 줄 | OCR (중앙값) | 인식 줄 | 정확도 | 판정 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        out.append(
            f"| {r.label} | {r.lines} | {r.seconds:.2f}초 | {r.found} | {r.accuracy:.0%} | "
            f"{judge(r.seconds, ocr_timeout)} |"
        )
    if recs:
        out += ["", "### 권장", ""] + [f"- {r}" for r in recs]
    return "\n".join(out) + "\n"


def parse_size(value: str) -> tuple[int, int]:
    try:
        w, h = (int(v) for v in value.lower().split("x"))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("크기는 1920x1080 형식") from exc
    if w < 320 or h < 240:
        raise argparse.ArgumentTypeError("너무 작다 (최소 320x240)")
    return w, h


def parse_lines(value: str) -> list[int]:
    try:
        counts = sorted({int(v) for v in value.split(",") if v.strip()})
    except ValueError as exc:
        raise argparse.ArgumentTypeError("줄 수는 5,20,40 형식") from exc
    if not counts or counts[0] < 1:
        raise argparse.ArgumentTypeError("줄 수는 1 이상")
    return counts


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "--size", type=parse_size, default=(1920, 1080), help="화면 크기 (기본 1920x1080)"
    )
    ap.add_argument(
        "--lines", type=parse_lines, default=LINE_COUNTS, help="글자 줄 수 (기본 5,20,40,60)"
    )
    ap.add_argument(
        "--runs", type=int, default=3, help="조건마다 반복 횟수, 중앙값을 쓴다 (기본 3)"
    )
    ap.add_argument(
        "--compare-orientation", action="store_true", help="줄 방향 판별을 끈 조건도 잰다"
    )
    ap.add_argument(
        "--partial",
        type=int,
        default=0,
        metavar="N",
        help="마지막 N 줄만 바뀐 화면을 화면 전체 OCR 과 바뀐 영역만 OCR 로 비교한다 (#111)",
    )
    ap.add_argument(
        "--compare-batch",
        action="store_true",
        help="인식 배치 크기를 바꾼 조건도 잰다 (설정이 1 이면 6, 아니면 1)",
    )
    bench_onednn.add_argument(ap)
    args = ap.parse_args()

    from app.core.config import Settings

    try:
        from app.services.ocr.paddle import PaddleOcrEngine
    except ImportError:
        sys.exit("PaddleOCR 이 없다: uv sync --group ocr 후 다시 실행")

    settings = Settings()
    info = machine_info()
    width, height = args.size
    screens = [make_screen(width, height, n) for n in args.lines]
    mkldnn_modes = bench_onednn.modes(args.mkldnn)
    if args.mkldnn == "off" and settings.ocr_enable_mkldnn:
        mkldnn_modes = [True]  # 옵션을 안 줬으면 서버 설정 그대로
    batch = settings.ocr_rec_batch_size
    batches = [batch] + ([compare_batch(batch)] if args.compare_batch else [])
    orientations = [settings.ocr_textline_orientation]
    if args.compare_orientation and settings.ocr_textline_orientation:
        orientations.append(False)
    conditions = [(o, m, b) for b in batches for o in orientations for m in mkldnn_modes]

    config = {
        "화면": f"{width}x{height}",
        "OCR_MAX_SIDE": str(settings.ocr_max_side),
        "OCR_MIN_SCALE": f"{settings.ocr_min_scale:g}",
        "OCR_REC_BATCH_SIZE": str(batch),
        "OCR_TIMEOUT_SECONDS": f"{settings.ocr_timeout_seconds:g}",
        "반복": f"{args.runs}회 중앙값",
    }
    print("시연 노트북 OCR 점검 (#106)")
    for k, v in {**info, **config}.items():
        print(f"  {k}: {v}")
    print()

    rows: list[Row] = []
    current: list[Row] = []
    for orientation, mkldnn, rec_batch in conditions:
        label = f"방향 판별 {'켬' if orientation else '끔'} · oneDNN {bench_onednn.label(mkldnn)}"
        if args.compare_batch:
            label += f" · 배치 {rec_batch}"
        print(f"[{label}] 엔진 준비 중…", flush=True)

        def factory(orientation=orientation, mkldnn=mkldnn, rec_batch=rec_batch):
            return PaddleOcrEngine(
                det_model=settings.ocr_det_model,
                rec_model=settings.ocr_rec_model,
                max_side=settings.ocr_max_side,
                textline_orientation=orientation,
                enable_mkldnn=mkldnn,
                min_scale=settings.ocr_min_scale,
                rec_batch_size=rec_batch,
            )

        engine, error = bench_onednn.start(factory)
        if engine is None:
            print(f"  실패: {error}")
            continue
        got = measure(
            label,
            engine.recognize,
            screens,
            args.runs,
            on_row=lambda r: print(
                f"  {r.lines}줄: {r.seconds:.2f}초, {r.found}줄 인식, 정확도 {r.accuracy:.0%} "
                f"{judge(r.seconds, settings.ocr_timeout_seconds)}",
                flush=True,
            ),
        )
        rows += got
        if (
            orientation == settings.ocr_textline_orientation
            and mkldnn == settings.ocr_enable_mkldnn
            and rec_batch == batch
        ):
            current = got
            if args.partial > 0:
                print(f"[바뀐 영역만 OCR, 마지막 {args.partial}줄 바뀜]", flush=True)
                rows += measure_partial(
                    engine,
                    width,
                    height,
                    args.lines,
                    args.partial,
                    args.runs,
                    settings.ocr_partial_max_area,
                    on_row=lambda r: print(
                        f"  {r.label} {r.lines}줄: {r.seconds:.2f}초, 정확도 {r.accuracy:.0%}",
                        flush=True,
                    ),
                )

    if not rows:
        sys.exit("잰 조건이 없다 (엔진을 만들지 못함)")
    recs = recommendations(
        info["구조"],
        info["전원"],
        settings.ocr_enable_mkldnn,
        settings.ocr_textline_orientation and not args.compare_orientation,
        settings.ocr_timeout_seconds,
        current or rows,
        batch=None if args.compare_batch else batch,
    )
    print()
    print(render(info, config, rows, settings.ocr_timeout_seconds, recs))


if __name__ == "__main__":
    main()
