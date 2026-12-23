"""시연 전 점검 (#9): 노션 백엔드 7장 체크리스트 중 서버만으로 확인할 수 있는 항목을 자동으로 돈다.

    uv run python scripts/demo_check.py --url http://localhost:8000
    uv run python scripts/demo_check.py --url http://<시연 서버>:8000 --allow-mock  # mock 허용

결과는 항목별 ✅ / ❌ / ⚠️ 표. Flutter 연결 상태의 지연·OCR 실패 기록은 docs/flutter-integration.md.
"""

import argparse
import io
import json
import os
import re
import statistics
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import httpx
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
IMAGES = ROOT / "tests" / "images"
API = "/api/v1"

# 저장소에 들어가면 안 되는 키 모양 (OpenAI sk-..., DeepL uuid:fx)
KEY_PATTERNS = [
    r"sk-[A-Za-z0-9_-]{20,}",
    r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}:fx",
]


@dataclass
class Check:
    name: str
    status: str  # pass | fail | warn
    detail: str

    @property
    def icon(self) -> str:
        return {"pass": "✅", "fail": "❌", "warn": "⚠️"}[self.status]


def png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def iou(a: dict, b: dict) -> float:
    ax1, ay1 = a["x"] + a["width"], a["y"] + a["height"]
    bx1, by1 = b["x"] + b["width"], b["y"] + b["height"]
    w = max(0, min(ax1, bx1) - max(a["x"], b["x"]))
    h = max(0, min(ay1, by1) - max(a["y"], b["y"]))
    inter = w * h
    union = a["width"] * a["height"] + b["width"] * b["height"] - inter
    return inter / union if union else 0.0


def screen(client: httpx.Client, data: bytes, mime: str = "image/png", **form):
    return client.post(
        f"{API}/screen-translations",
        files={"image": ("frame.png", data, mime)},
        data={"frameId": "demo", "targetLanguage": "ko", **form},
    )


def check_health(client: httpx.Client, allow_mock: bool) -> Check:
    body = client.get(f"{API}/health").json()
    if body["status"] != "ok":
        return Check("서버 상태 /health", "fail", json.dumps(body, ensure_ascii=False))
    if body["mockMode"] and not allow_mock:
        return Check("서버 상태 /health", "fail", "MOCK_MODE=true (시연은 실제 엔진으로)")
    engines = f"OCR {body['ocr']['engine']}, 번역 {body['translator']['provider']}"
    mock_engine = body["mockMode"] or "mock" in (
        body["ocr"]["engine"],
        body["translator"]["provider"],
    )
    if mock_engine:
        return Check("서버 상태 /health", "warn", f"mock 엔진 사용 중 · {engines}")
    return Check("서버 상태 /health", "pass", engines)


def check_ocr_accuracy(client: httpx.Client, mock: bool) -> Check:
    truth_all = json.loads((IMAGES / "ground_truth.json").read_text(encoding="utf-8"))
    exact = located = total = 0
    for name, truth in truth_all.items():
        res = client.post(
            f"{API}/ocr",
            files={"image": (name, (IMAGES / name).read_bytes(), "image/png")},
            data={"frameId": name},
        )
        blocks = res.json().get("blocks", [])
        for gt in truth:
            total += 1
            hit = next((b for b in blocks if b["text"] == gt["text"]), None)
            if hit:
                exact += 1
                located += iou(hit["bbox"], gt["bbox"]) >= 0.5
    detail = f"문장 {exact}/{total} 일치, 위치 {located}/{total} (IoU ≥ 0.5)"
    if mock:
        return Check("테스트 이미지 영어·좌표", "warn", f"mock OCR 이라 의미 없음 · {detail}")
    ok = exact >= total * 0.95 and located >= total * 0.9
    return Check("테스트 이미지 영어·좌표", "pass" if ok else "fail", detail)


def check_translation(client: httpx.Client) -> Check:
    body = screen(client, (IMAGES / "dialog_1.png").read_bytes()).json()
    pairs = [(b["text"], b["translatedText"]) for b in body.get("blocks", [])]
    missing = [t for t, tr in pairs if not tr]
    korean = [tr for _, tr in pairs if tr and re.search("[가-힣]", tr)]
    sample = " / ".join(f"{t} → {tr}" for t, tr in pairs[:2])
    if missing or not pairs:
        return Check("한국어 번역", "fail", f"번역 없는 문장 {len(missing)}개")
    if len(korean) < len(pairs):
        return Check("한국어 번역", "warn", f"한글이 없는 번역 있음 (mock?) · {sample}")
    return Check("한국어 번역", "pass", sample)


def check_dedup(client: httpx.Client) -> Check:
    data = (IMAGES / "menu_1.png").read_bytes()
    session = f"demo-check-{int(time.time())}"
    first = screen(client, data, sessionId=session).json()
    second = screen(client, data, sessionId=session).json()
    client.delete(f"{API}/sessions/{session}")
    cached = all(b["cached"] for b in second["blocks"])
    ok = second["skipped"] and second["timings"]["ocrMs"] == 0 and cached
    detail = (
        f"1회 OCR {first['timings']['ocrMs']}ms → 2회 skipped={second['skipped']}, "
        f"OCR {second['timings']['ocrMs']}ms, 번역 캐시 {cached}"
    )
    return Check("같은 화면 반복 시 OCR·번역 생략", "pass" if ok else "fail", detail)


def check_low_confidence(client: httpx.Client) -> Check:
    body = screen(client, (IMAGES / "menu_1.png").read_bytes(), minConfidence="0.99").json()
    low = [b for b in body["blocks"] if b["confidence"] < 0.99]
    ok = not low
    return Check(
        "저신뢰 결과 제외", "pass" if ok else "fail", f"기준 0.99 미만 블록 {len(low)}개 반환"
    )


def check_errors(client: httpx.Client) -> Check:
    problems = []
    res = screen(client, b"not an image", mime="text/plain")
    if res.status_code != 415:
        problems.append(f"PNG 아님 → {res.status_code}")
    res = screen(client, png(Image.new("RGB", (8, 8))), targetLanguage="xx")
    if res.json().get("error", {}).get("code") != "UNSUPPORTED_LANGUAGE":
        problems.append(f"없는 언어 → {res.status_code}")
    res = screen(client, b"\x89PNG broken", mime="image/png")
    if res.status_code != 422:
        problems.append(f"깨진 이미지 → {res.status_code}")
    detail = "415·400·422 형식 확인" if not problems else ", ".join(problems)
    return Check("오류 응답 형식", "fail" if problems else "pass", detail)


def check_latency(client: httpx.Client, runs: int) -> Check:
    data = (IMAGES / "dialog_2.png").read_bytes()
    times = []
    for _ in range(runs):
        start = time.perf_counter()
        screen(client, data)  # sessionId 없이 매번 OCR
        times.append((time.perf_counter() - start) * 1000)
    med, worst = statistics.median(times), max(times)
    ok = worst < 3000
    return Check(
        "OCR+번역 3초 이내 (NFR-01)",
        "pass" if ok else "fail",
        f"중앙값 {med:.0f}ms, 최대 {worst:.0f}ms ({runs}회, 1280×720, 네트워크 포함)",
    )


def check_no_keys_in_repo() -> Check:
    try:
        out = subprocess.run(
            ["git", "grep", "-nE", "|".join(KEY_PATTERNS), "--", ".", ":!*.lock"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return Check("API 키가 저장소에 없음", "warn", "git 없음, 확인 못 함")
    hits = [line.split(":", 2)[0] for line in out.stdout.splitlines()]
    if hits:
        return Check("API 키가 저장소에 없음", "fail", f"키 모양 발견: {sorted(set(hits))}")
    return Check("API 키가 저장소에 없음", "pass", "추적 파일에 키 모양 없음")


def run_checks(client: httpx.Client, allow_mock: bool = False, runs: int = 5) -> list[Check]:
    mock = client.get(f"{API}/health").json()["mockMode"]
    return [
        check_health(client, allow_mock),
        check_ocr_accuracy(client, mock),
        check_translation(client),
        check_dedup(client),
        check_low_confidence(client),
        check_errors(client),
        check_latency(client, runs),
        check_no_keys_in_repo(),
    ]


def auth_headers() -> dict[str, str]:
    """서버에 APP_TOKEN 이 있으면 같은 값을 환경 변수 APP_TOKEN 으로 주고 실행한다 (#91, #92)."""
    token = os.environ.get("APP_TOKEN", "")
    return {"X-App-Token": token} if token else {}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--allow-mock", action="store_true", help="mock 모드여도 실패로 보지 않음")
    ap.add_argument("--runs", type=int, default=5, help="지연 측정 반복 횟수")
    args = ap.parse_args()

    with httpx.Client(base_url=args.url, timeout=30, headers=auth_headers()) as client:
        checks = run_checks(client, args.allow_mock, args.runs)

    print(f"시연 전 점검 · {args.url}\n")
    print("| | 항목 | 결과 |")
    print("| --- | --- | --- |")
    for c in checks:
        print(f"| {c.icon} | {c.name} | {c.detail} |")
    failed = [c for c in checks if c.status == "fail"]
    print(f"\n{len(checks) - len(failed)}/{len(checks)} 통과")
    print("수동 확인: Flutter 연결 지연·OCR 실패 기록(#8), 시연 서버 환경(docs/deploy.md)")
    print("이미지 미저장은 tests/test_no_storage.py 와 docs/privacy.md 로 확인")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
