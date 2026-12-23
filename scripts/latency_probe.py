"""왕복 지연 측정 (#8): 앱이 하는 것처럼 캡처 이미지를 인코딩해 보내고 단계별 시간을 잰다.

앱 PC(또는 같은 와이파이의 다른 PC)에서 서버 주소를 주고 실행한다.

    uv run python scripts/latency_probe.py --url http://<서버 IP>:8000
    uv run python scripts/latency_probe.py --url http://localhost:8000 --format jpeg --runs 10
    uv run python scripts/latency_probe.py --images "shots/*.png"
    uv run python scripts/latency_probe.py --url http://<서버 IP>:8000 --interval 1 --runs 20

두 흐름을 비교해 기본 흐름을 정하는 데 쓴다 (노션 백엔드 4장, NFR-01 3초).
- integrated: POST /screen-translations 한 번
- split:      POST /ocr → 바뀐 문장만 POST /translations

표의 "네트워크·기타" = 클라이언트가 잰 왕복 시간 - 서버가 적은 처리 시간 (전송, 직렬화, 대기).

--interval 을 주면 앱처럼 프레임 사이를 그만큼 띄워 보낸다. 방송 송출과 함께 돌려
와이파이 업로드를 나눠 쓸 때의 지연을 잰다 (#86).
"""

import argparse
import glob
import io
import os
import statistics
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import httpx
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
API = "/api/v1"


@dataclass
class Sample:
    """한 프레임의 단계별 ms."""

    encode: float
    roundtrip: float
    server: dict[str, float] = field(default_factory=dict)

    @property
    def server_total(self) -> float:
        return sum(self.server.values())

    @property
    def network(self) -> float:
        return max(0.0, self.roundtrip - self.server_total)

    @property
    def total(self) -> float:
        return self.encode + self.roundtrip


def encode(img: Image.Image, fmt: str, quality: int = 85) -> tuple[bytes, str, float]:
    """앱의 캡처 인코딩 흉내. 반환: (바이트, MIME, ms)."""
    start = time.perf_counter()
    buf = io.BytesIO()
    if fmt == "jpeg":
        img.convert("RGB").save(buf, format="JPEG", quality=quality)
        mime = "image/jpeg"
    else:
        img.save(buf, format="PNG")
        mime = "image/png"
    return buf.getvalue(), mime, (time.perf_counter() - start) * 1000


def _post(client: httpx.Client, path: str, **kwargs) -> tuple[dict, float]:
    start = time.perf_counter()
    res = client.post(f"{API}{path}", **kwargs)
    elapsed = (time.perf_counter() - start) * 1000
    if res.status_code != 200:
        raise RuntimeError(f"{path} → {res.status_code}: {res.text[:200]}")
    return res.json(), elapsed


def probe_integrated(
    client: httpx.Client, img: Image.Image, fmt: str, frame_id: str, target: str = "ko"
) -> Sample:
    data, mime, encode_ms = encode(img, fmt)
    body, roundtrip = _post(
        client,
        "/screen-translations",
        files={"image": (f"frame.{fmt}", data, mime)},
        data={"frameId": frame_id, "targetLanguage": target},
    )
    t = body["timings"]
    # totalMs 는 decode·ocr·translate 를 포함한 서버 전체 시간. 나머지는 서버 안 기타 처리
    server = {
        "decode": t["decodeMs"],
        "ocr": t["ocrMs"],
        "translate": t["translateMs"],
        "server_other": max(0, t["totalMs"] - t["decodeMs"] - t["ocrMs"] - t["translateMs"]),
    }
    return Sample(encode_ms, roundtrip, server)


def probe_split(
    client: httpx.Client, img: Image.Image, fmt: str, frame_id: str, target: str = "ko"
) -> Sample:
    data, mime, encode_ms = encode(img, fmt)
    ocr, ocr_rt = _post(
        client,
        "/ocr",
        files={"image": (f"frame.{fmt}", data, mime)},
        data={"frameId": frame_id},
    )
    server = {"decode": ocr["timings"]["decodeMs"], "ocr": ocr["timings"]["ocrMs"]}
    roundtrip = ocr_rt
    items = [{"id": b["id"], "text": b["text"]} for b in ocr["blocks"] if b["changed"]]
    if items:
        tr, tr_rt = _post(
            client,
            "/translations",
            json={
                "requestId": frame_id,
                "sourceLanguage": "en",
                "targetLanguage": target,
                "items": items[:50],
            },
        )
        server["translate"] = tr["timings"]["translateMs"]
        roundtrip += tr_rt
    return Sample(encode_ms, roundtrip, server)


def percentile(values: list[float], p: float) -> float:
    ordered = sorted(values)
    k = min(len(ordered) - 1, max(0, round(p / 100 * (len(ordered) - 1))))
    return ordered[k]


def summarize(samples: list[Sample]) -> dict[str, tuple[float, float]]:
    """단계별 (중앙값, p90)."""
    stages: dict[str, list[float]] = {"encode": [s.encode for s in samples]}
    for key in ("decode", "ocr", "translate", "server_other"):
        values = [s.server.get(key, 0.0) for s in samples]
        if any(values):
            stages[key] = values
    stages["network"] = [s.network for s in samples]
    stages["total"] = [s.total for s in samples]
    return {k: (statistics.median(v), percentile(v, 90)) for k, v in stages.items()}


LABELS = {
    "encode": "인코딩 (앱)",
    "decode": "디코딩 (서버)",
    "ocr": "OCR (서버)",
    "translate": "번역 (서버)",
    "server_other": "서버 기타",
    "network": "네트워크·기타",
    "total": "**합계**",
}


def table(results: dict[str, dict[str, tuple[float, float]]]) -> str:
    flows = list(results)
    lines = [
        "| 단계 | " + " | ".join(f"{f} 중앙값 ms | {f} p90 ms" for f in flows) + " |",
        "| --- |" + " --- | --- |" * len(flows),
    ]
    for key, label in LABELS.items():
        cells = []
        for f in flows:
            med, p90 = results[f].get(key, (0.0, 0.0))
            cells.append(f"{med:.0f} | {p90:.0f}")
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


NFR01_MS = 3000


def run_flow(
    client: httpx.Client,
    probe: Callable[..., Sample],
    images: list[Image.Image],
    fmt: str,
    runs: int,
    interval: float = 0.0,
    sleep: Callable[[float], None] = time.sleep,
) -> list[Sample]:
    """워밍업 1회 뒤 이미지 × runs 프레임을 보낸다. interval 초만큼 프레임 시작 간격을 맞춘다."""
    flow = probe.__name__.removeprefix("probe_")
    probe(client, images[0], fmt, "warmup")
    samples = []
    n = 0
    for _ in range(runs):
        for img in images:
            n += 1
            start = time.perf_counter()
            # sessionId 를 보내지 않으므로 매번 OCR 한다 (중복 생략 없이 최악 기준)
            samples.append(probe(client, img, fmt, f"{flow}-{n}"))
            if interval > 0:
                sleep(max(0.0, interval - (time.perf_counter() - start)))
    return samples


def over_budget(samples: list[Sample], budget_ms: float = NFR01_MS) -> str:
    """NFR-01(3초) 초과 횟수와 최댓값 한 줄."""
    over = sum(s.total > budget_ms for s in samples)
    worst = max(s.total for s in samples)
    return f"{len(samples)}프레임, 3초 초과 {over}회, 최대 {worst:.0f} ms"


def auth_headers() -> dict[str, str]:
    """서버에 APP_TOKEN 이 있으면 같은 값을 환경 변수 APP_TOKEN 으로 주고 실행한다 (#91, #92)."""
    token = os.environ.get("APP_TOKEN", "")
    return {"X-App-Token": token} if token else {}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--images", default=str(ROOT / "tests" / "images" / "*.png"))
    ap.add_argument("--format", choices=["png", "jpeg"], default="png")
    ap.add_argument("--flows", default="integrated,split")
    ap.add_argument("--runs", type=int, default=3, help="이미지마다 반복 횟수")
    ap.add_argument("--timeout", type=float, default=30.0)
    ap.add_argument(
        "--interval", type=float, default=0.0, help="프레임 시작 간격(초). 0 = 쉬지 않고 연속"
    )
    args = ap.parse_args()

    paths = sorted(glob.glob(args.images))
    if not paths:
        sys.exit(f"이미지 없음: {args.images}")
    images = [Image.open(p).convert("RGB") for p in paths]

    probes = {"integrated": probe_integrated, "split": probe_split}
    results = {}
    with httpx.Client(base_url=args.url, timeout=args.timeout, headers=auth_headers()) as client:
        health = client.get(f"{API}/health").json()
        print(f"서버: {args.url} · {health}")
        print(f"이미지 {len(images)}장 × {args.runs}회 · 형식 {args.format}\n")
        if args.interval > 0:
            print(f"프레임 간격 {args.interval}초\n")
        for flow in args.flows.split(","):
            samples = run_flow(client, probes[flow], images, args.format, args.runs, args.interval)
            results[flow] = summarize(samples)
            print(f"{flow}: {over_budget(samples)}")

    print()
    print(table(results))


if __name__ == "__main__":
    main()
