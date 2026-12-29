"""시연 전에 OCR·음성 인식 모델을 미리 내려받는다 (#36). 시연장 인터넷 없이 첫 실행이 되게.

    uv sync --group ocr --group stt
    uv run python scripts/prefetch_models.py

.env 의 OCR_DET_MODEL·OCR_REC_MODEL·OCR_KOREAN_REC_MODEL·STT_MODEL 대로 받는다.
받은 뒤에는 scripts/serve.py --offline 으로 인터넷 없이 띄울 수 있다.
번역(DeepL·OpenAI)은 클라우드 API 라 인터넷이 있어야 한다.
"""

import argparse
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.core.config import Settings  # noqa: E402


def folder_size_mb(path: Path) -> float:
    if not path.exists():
        return 0.0
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) / 1e6


def prefetch_ocr(settings: Settings) -> bool:
    try:
        from PIL import Image

        from app.services.ocr.paddle import PaddleOcrEngine
    except ImportError:
        print("  ❌ OCR: paddleocr 미설치 → uv sync --group ocr --group stt")
        return False
    start = time.perf_counter()
    # 번역 언어가 일본어일 때 쓰는 한국어 인식 모델도 받는다 (#139). 비워 두면 건너뜀
    rec_models = [settings.ocr_rec_model]
    if settings.ocr_korean_rec_model:
        rec_models.append(settings.ocr_korean_rec_model)
    for rec_model in rec_models:
        # 글자 방향 판별 모델(#17)은 엔진 기본값으로 함께 받는다
        engine = PaddleOcrEngine(
            det_model=settings.ocr_det_model,
            rec_model=rec_model,
            enable_mkldnn=settings.ocr_enable_mkldnn,
        )
        engine.recognize(Image.new("RGB", (320, 120), "white"))  # 한 번 돌려 모두 받았는지 확인
    cache = Path.home() / ".paddlex" / "official_models"
    print(
        f"  ✅ OCR: {settings.ocr_det_model}, {', '.join(rec_models)} "
        f"({time.perf_counter() - start:.1f}s, {cache} {folder_size_mb(cache):.0f}MB)"
    )
    return True


def prefetch_stt(settings: Settings) -> bool:
    if not settings.enable_audio_stream:
        print("  - 음성 인식: ENABLE_AUDIO_STREAM=false 라서 건너뜀")
        return True
    if settings.stt_engine != "whisper":
        print(f"  - 음성 인식: STT_ENGINE={settings.stt_engine} 라서 건너뜀")
        return True
    try:
        from app.services.stt.whisper import WhisperRecognizer
    except ImportError:
        print("  ⚠️ 음성 인식: faster-whisper 미설치 → 음성 자막을 쓰려면 --group stt")
        return True  # 선택 기능
    start = time.perf_counter()
    rec = WhisperRecognizer(settings.stt_model)
    rec.transcribe(b"\x00\x00" * 16000, 16000, "en")
    print(f"  ✅ 음성 인식: Whisper {settings.stt_model} ({time.perf_counter() - start:.1f}s)")
    return True


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="시연용 모델 미리 받기")
    ap.add_argument("--skip-ocr", action="store_true")
    ap.add_argument("--skip-stt", action="store_true")
    args = ap.parse_args(argv)
    os.chdir(ROOT)
    settings = Settings()
    print("모델 미리 받기 (처음이면 수십 초~몇 분)")
    ok = True
    if not args.skip_ocr:
        ok &= prefetch_ocr(settings)
    if not args.skip_stt:
        ok &= prefetch_stt(settings)
    if ok:
        print("\n완료. 인터넷 없이 띄우려면: uv run python scripts/serve.py --offline")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
