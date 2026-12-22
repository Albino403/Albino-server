"""OCR 벤치마크 공용 --mkldnn 옵션 (#7, #71).

PaddleOCR 의 oneDNN(MKLDNN) CPU 가속을 켠 상태·끈 상태로 잰다.
서버 설정 OCR_ENABLE_MKLDNN 과 같은 값이다.
x86 CPU 에서 paddlepaddle 3.3.1 + PP-OCRv6 조합은 켜면 첫 추론이 실패하므로 (#71),
엔진을 만들고 글자가 있는 이미지로 한 번 돌려 보고, 실패하면 오류를 돌려줘 다음 조건으로 넘어간다.
"""

import argparse
from collections.abc import Callable
from typing import TypeVar

from PIL import Image, ImageDraw, ImageFont

CHOICES = ("off", "on", "both")
E = TypeVar("E")


def add_argument(ap: argparse.ArgumentParser) -> None:
    ap.add_argument(
        "--mkldnn",
        choices=CHOICES,
        default="off",
        help="oneDNN CPU 가속 (OCR_ENABLE_MKLDNN). both 면 끈 상태와 켠 상태를 차례로 잰다. "
        "x86 에서 켜면 실패할 수 있다 (#71)",
    )


def modes(choice: str) -> list[bool]:
    """--mkldnn 값 → 잴 순서. 끈 상태(서버 기본값)를 먼저 잰다."""
    return {"off": [False], "on": [True], "both": [False, True]}[choice]


def label(enabled: bool) -> str:
    return "켬" if enabled else "끔"


def warmup_image() -> Image.Image:
    """글자가 있는 이미지. 빈 이미지는 인식 모델까지 가지 않아 oneDNN 오류를 놓칠 수 있다."""
    img = Image.new("RGB", (640, 360), "white")
    ImageDraw.Draw(img).text(
        (40, 150), "oneDNN check", fill="black", font=ImageFont.load_default(size=48)
    )
    return img


def start(factory: Callable[[], E]) -> tuple[E | None, str | None]:
    """엔진을 만들고 워밍업한다. (엔진, None) 또는 실패하면 (None, 오류 한 줄)."""
    try:
        engine = factory()
        engine.recognize(warmup_image())  # type: ignore[attr-defined]
    except Exception as exc:  # noqa: BLE001 — 어떤 오류든 기록하고 다음 조건으로 넘어간다
        first = str(exc).strip().splitlines()[0] if str(exc).strip() else ""
        return None, f"{type(exc).__name__}: {first}"[:200]
    return engine, None
