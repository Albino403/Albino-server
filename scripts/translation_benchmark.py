"""번역 PoC 벤치마크: DeepL vs OpenAI 품질·속도·비용 비교 (TRN-01, 02).

    uv run python scripts/translation_benchmark.py
    uv run python scripts/translation_benchmark.py --providers deepl --runs 1
    uv run python scripts/translation_benchmark.py \
        --deepl-usd-per-1m-chars 25 --openai-usd-per-1m-input 0.4 --openai-usd-per-1m-output 1.6 \
        --out docs/translation-results.md

키는 .env 의 DEEPL_API_KEY / OPENAI_API_KEY 에서 읽는다 (키 값은 출력하지 않는다).
키가 없는 서비스는 건너뛴다. 가격은 바뀌므로 공식 가격표를 보고 옵션으로 넣는다.
테스트 문장: tests/data/translation_samples.json (참고 번역 포함)
"""

import argparse
import asyncio
import json
import statistics
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.core.config import get_settings  # noqa: E402
from app.services.translation.deepl_translator import DeepLTranslator  # noqa: E402
from app.services.translation.openai_translator import OpenAITranslator  # noqa: E402

SAMPLES = ROOT / "tests" / "data" / "translation_samples.json"


def chrf(hypothesis: str, reference: str, max_n: int = 6, beta: float = 2.0) -> float:
    """문자 n-gram F-score (0~100). 참고 번역과 얼마나 비슷한지 보는 대략적인 지표."""
    hyp, ref = hypothesis.replace(" ", ""), reference.replace(" ", "")
    scores = []
    for n in range(1, max_n + 1):
        h = Counter(hyp[i : i + n] for i in range(len(hyp) - n + 1))
        r = Counter(ref[i : i + n] for i in range(len(ref) - n + 1))
        if not h or not r:
            continue
        overlap = sum((h & r).values())
        precision, recall = overlap / sum(h.values()), overlap / sum(r.values())
        if precision + recall == 0:
            scores.append(0.0)
            continue
        scores.append((1 + beta**2) * precision * recall / (beta**2 * precision + recall))
    return 100 * statistics.mean(scores) if scores else 0.0


def build_translators(names: list[str]) -> dict:
    settings = get_settings()
    translators = {}
    if "deepl" in names:
        if settings.deepl_api_key:
            translators["deepl"] = DeepLTranslator(settings.deepl_api_key)
        else:
            print("DEEPL_API_KEY 없음 → deepl 건너뜀", file=sys.stderr)
    if "openai" in names:
        if settings.openai_api_key:
            translators["openai"] = OpenAITranslator(settings.openai_api_key, settings.openai_model)
        else:
            print("OPENAI_API_KEY 없음 → openai 건너뜀", file=sys.stderr)
    return translators


def estimate_cost(name: str, usage: dict, args) -> float | None:
    if name == "deepl" and args.deepl_usd_per_1m_chars is not None:
        return usage.get("billed_characters", 0) / 1e6 * args.deepl_usd_per_1m_chars
    if (
        name == "openai"
        and args.openai_usd_per_1m_input is not None
        and args.openai_usd_per_1m_output is not None
    ):
        return (
            usage.get("input_tokens", 0) / 1e6 * args.openai_usd_per_1m_input
            + usage.get("output_tokens", 0) / 1e6 * args.openai_usd_per_1m_output
        )
    return None


async def benchmark(name: str, translator, samples: list[dict], args) -> dict:
    texts = [s["text"] for s in samples]

    batch_ms, outputs, usage = [], [], {}
    for _ in range(args.runs):
        start = time.perf_counter()
        outputs = await translator.translate(texts, "en", "ko", "game")
        batch_ms.append((time.perf_counter() - start) * 1000)
        usage = dict(translator.last_usage)

    single_ms = []
    for text in texts[: args.single]:
        start = time.perf_counter()
        await translator.translate([text], "en", "ko", "game")
        single_ms.append((time.perf_counter() - start) * 1000)

    scores = [chrf(o, s["reference"]) for o, s in zip(outputs, samples, strict=True)]
    cost = estimate_cost(name, usage, args)
    return {
        "name": name,
        "model": getattr(translator, "model", "-"),
        "batch_ms": round(statistics.median(batch_ms)),
        "single_ms": round(statistics.median(single_ms)) if single_ms else None,
        "chrf": round(statistics.mean(scores), 1),
        "usage": usage,
        "cost_batch": cost,
        "cost_per_1000": cost / len(texts) * 1000 if cost is not None else None,
        "outputs": outputs,
    }


def render(results: list[dict], samples: list[dict], runs: int, single: int) -> str:
    lines = [
        "## 요약",
        "",
        f"테스트 문장 {len(samples)}개, 묶음 번역 {runs}회 중앙값, 한 문장 번역 {single}개 중앙값.",
        "",
        "| 서비스 | 모델 | 묶음 번역 ms | 한 문장 ms | chrF "
        "| 사용량 (1회) | 비용 (1회) | 1,000문장당 비용 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in results:
        usage = ", ".join(f"{k}={v}" for k, v in r["usage"].items())
        cost = f"${r['cost_batch']:.5f}" if r["cost_batch"] is not None else "가격 입력 필요"
        per_k = f"${r['cost_per_1000']:.4f}" if r["cost_per_1000"] is not None else "-"
        lines.append(
            f"| {r['name']} | {r['model']} | {r['batch_ms']} | {r['single_ms']} | {r['chrf']} "
            f"| {usage} | {cost} | {per_k} |"
        )
    lines += [
        "",
        "chrF 는 참고 번역과의 문자 겹침 정도라 **대략적인 참고용**이다.",
        "품질은 아래 표를 사람이 보고 판단한다.",
        "",
        "## 번역 결과",
        "",
        "| 분류 | 원문 | 참고 번역 | " + " | ".join(r["name"] for r in results) + " |",
        "| --- | --- | --- | " + " | ".join("---" for _ in results) + " |",
    ]
    for i, s in enumerate(samples):
        cells = " | ".join(r["outputs"][i].replace("|", "\\|") for r in results)
        lines.append(f"| {s['category']} | {s['text']} | {s['reference']} | {cells} |")
    return "\n".join(lines) + "\n"


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--providers", default="deepl,openai")
    ap.add_argument("--runs", type=int, default=3, help="묶음 번역 반복 횟수")
    ap.add_argument("--single", type=int, default=5, help="한 문장씩 번역해 볼 개수")
    ap.add_argument("--deepl-usd-per-1m-chars", type=float)
    ap.add_argument("--openai-usd-per-1m-input", type=float)
    ap.add_argument("--openai-usd-per-1m-output", type=float)
    ap.add_argument("--out", type=Path, help="결과 마크다운 저장 경로")
    args = ap.parse_args()

    samples = json.loads(SAMPLES.read_text(encoding="utf-8"))
    translators = build_translators(args.providers.split(","))
    if not translators:
        print("사용할 수 있는 번역 서비스가 없습니다. .env 에 API 키를 넣으세요.", file=sys.stderr)
        return 1

    results = []
    for name, translator in translators.items():
        print(f"[{name}] 측정 중...", file=sys.stderr)
        results.append(await benchmark(name, translator, samples, args))

    report = render(results, samples, args.runs, args.single)
    print(report)
    if args.out:
        args.out.write_text(report, encoding="utf-8")
        print(f"저장: {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
