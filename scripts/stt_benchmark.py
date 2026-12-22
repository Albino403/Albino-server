"""Whisper 로컬 음성 인식 지연·정확도 측정 (#15). 결과는 docs/stt-poc.md 에 기록한다.

macOS 의 `say` 로 게임·영상 대사 같은 영어 문장을 읽혀 16kHz mono PCM 을 만들고,
문장 하나(= Segmenter 의 final 하나)를 인식하는 데 걸리는 시간과 단어 오류율(WER)을 잰다.
합성 음성은 임시 폴더에서만 만들고 지운다.

실행 (macOS, uv sync --group stt):
    uv run python scripts/stt_benchmark.py --model base.en --model small.en
"""

import argparse
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

SENTENCES = [
    "Welcome, adventurer!",
    "The dragon is sleeping in the northern cave.",
    "Press the space bar to jump over the gap.",
    "You need three more keys to open the gate.",
    "Quest complete. Return to the village elder for your reward.",
    "Watch out, enemies are coming from the left side!",
    "In the previous chapter, we learned how cells divide.",
    "Thanks for watching, and don't forget to subscribe.",
]


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def wer(ref: str, hyp: str) -> float:
    """단어 오류율: 편집 거리 / 정답 단어 수."""
    r, h = words(ref), words(hyp)
    prev = list(range(len(h) + 1))
    for i, rw in enumerate(r, 1):
        cur = [i] + [0] * len(h)
        for j, hw in enumerate(h, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (rw != hw))
        prev = cur
    return prev[-1] / max(1, len(r))


def synthesize(text: str, workdir: Path, index: int, voice: str) -> bytes:
    aiff = workdir / f"{index}.aiff"
    wav = workdir / f"{index}.wav"
    subprocess.run(["say", "-v", voice, "-o", str(aiff), text], check=True)
    subprocess.run(
        ["afconvert", "-f", "WAVE", "-d", "LEI16@16000", "-c", "1", str(aiff), str(wav)],
        check=True,
    )
    with wave.open(str(wav)) as w:
        assert w.getframerate() == 16000 and w.getnchannels() == 1
        return w.readframes(w.getnframes())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", action="append", help="여러 번 줄 수 있다 (기본 base.en)")
    # 시스템 기본 음성이 한국어면 영어를 한국어 억양으로 읽으므로 영어 음성을 고정한다
    parser.add_argument("--voice", action="append", help="say 음성 (기본 Samantha, Daniel)")
    parser.add_argument("--repeat", type=int, default=3, help="문장마다 반복 횟수")
    args = parser.parse_args()
    if not shutil.which("say"):
        raise SystemExit("macOS 의 say 명령이 필요하다")

    from app.services.stt.whisper import WhisperRecognizer

    workdir = Path(tempfile.mkdtemp(prefix="albino-stt-"))
    try:
        voices = args.voice or ["Samantha", "Daniel"]
        cases = [(s, v) for v in voices for s in SENTENCES]
        clips = [synthesize(s, workdir, i, v) for i, (s, v) in enumerate(cases)]
    finally:
        shutil.rmtree(workdir)

    for model in args.model or ["base.en"]:
        t0 = time.perf_counter()
        rec = WhisperRecognizer(model)
        load = time.perf_counter() - t0
        rec.transcribe(clips[0], 16000, "en")  # 워밍업
        times, rtf, errors = [], [], []
        print(f"\n## {model} (로드 {load:.1f}s)")
        for (text, voice), pcm in zip(cases, clips, strict=True):
            audio_s = len(pcm) / 2 / 16000
            for _ in range(args.repeat):
                t = time.perf_counter()
                hyp = rec.transcribe(pcm, 16000, "en")
                dt = time.perf_counter() - t
                times.append(dt)
                rtf.append(dt / audio_s)
            errors.append(wer(text, hyp))
            print(f"- {voice} {audio_s:.1f}s {dt * 1000:.0f}ms WER {errors[-1]:.2f} | {hyp}")
        print(
            f"중앙값 {statistics.median(times) * 1000:.0f}ms, "
            f"최대 {max(times) * 1000:.0f}ms, "
            f"RTF 중앙값 {statistics.median(rtf):.2f}, "
            f"평균 WER {statistics.mean(errors):.3f}"
        )


if __name__ == "__main__":
    main()
