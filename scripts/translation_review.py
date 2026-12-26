"""번역 품질 확인 (#9): 실제 스크린샷을 서버에 보내 원문 → 번역을 화면별로 모아 본다.

    uv run python scripts/translation_review.py --url http://localhost:8000
    uv run python scripts/translation_review.py --url http://<서버>:8000 --dir <스크린샷 폴더>

- 이미지 폴더의 labels.json 순서대로 POST /screen-translations 를 한 번씩 보낸다 (세션 없음).
- 결과는 마크다운 표 (화면, 원문, 번역, 오류)와 단계별 처리 시간. 품질은 사람이 읽고 판단한다.
- 서버가 실제 번역기(DeepL 등)를 쓰면 **번역 비용이 든다.** 13장 기준 약 3천 글자.
- 이미지는 메모리에서 보내기만 하고 저장하지 않는다. APP_TOKEN 환경 변수가 있으면 헤더로 보낸다.
"""

import argparse
import json
import os
import statistics
import sys
from dataclasses import dataclass, field
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
API = "/api/v1"


@dataclass
class Screen:
    name: str
    kind: str
    pairs: list[tuple[str, str, str | None]] = field(default_factory=list)  # 원문, 번역, 오류
    timings: dict[str, int] = field(default_factory=dict)


def review(client: httpx.Client, folder: Path) -> list[Screen]:
    labels = json.loads((folder / "labels.json").read_text(encoding="utf-8"))
    screens = []
    for i, (name, label) in enumerate(labels.items(), start=1):
        path = folder / name
        if not path.exists():
            print(f"  ! {name}: 파일 없음, 건너뜀", file=sys.stderr)
            continue
        response = client.post(
            f"{API}/screen-translations",
            files={"image": (name, path.read_bytes())},
            data={"sourceLanguage": "en", "targetLanguage": "ko", "frameId": f"review-{i}"},
        )
        response.raise_for_status()
        body = response.json()
        screen = Screen(name, label.get("kind", "other"), timings=body.get("timings") or {})
        for block in body["blocks"]:
            screen.pairs.append(
                (block["text"], block.get("translatedText") or "", block.get("error"))
            )
        screens.append(screen)
    return screens


def cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def report(screens: list[Screen]) -> str:
    lines = ["| 화면 | 원문 | 번역 | 오류 |", "| --- | --- | --- | --- |"]
    for s in screens:
        for source, target, error in s.pairs:
            lines.append(f"| {s.name} | {cell(source)} | {cell(target)} | {error or ''} |")
    lines += ["", "| 단계 | 중앙값 ms | 최대 ms |", "| --- | --- | --- |"]
    for key in ("ocrMs", "translateMs", "totalMs"):
        values = [s.timings[key] for s in screens if key in s.timings]
        if values:
            lines.append(f"| {key} | {statistics.median(values):.0f} | {max(values)} |")
    chars = sum(len(src) for s in screens for src, _, _ in s.pairs)
    blocks = sum(len(s.pairs) for s in screens)
    lines += [
        "",
        f"화면 {len(screens)}장 · 문장 {blocks}개 · 원문 {chars}자 (번역 캐시에 없던 만큼 청구)",
    ]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--dir", type=Path, default=ROOT / "tests" / "images" / "real")
    args = ap.parse_args()
    token = os.environ.get("APP_TOKEN", "")
    headers = {"X-App-Token": token} if token else {}
    with httpx.Client(base_url=args.url, headers=headers, timeout=30) as client:
        screens = review(client, args.dir)
    print(report(screens))
    return 0


if __name__ == "__main__":
    sys.exit(main())
