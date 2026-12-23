"""시연 서버 실행 (#36). 시연 PC(발표용 노트북)에서 한 번에 서버를 띄운다.

    uv run python scripts/serve.py              # 점검 후 실행 (0.0.0.0:8000)
    uv run python scripts/serve.py --offline    # 인터넷 없이: 미리 받은 모델만 쓴다
    uv run python scripts/serve.py --check      # 점검만 하고 끝 (문제가 있으면 종료 코드 1)

- 어느 폴더에서 실행해도 저장소 폴더의 .env 를 읽는다.
- 워커는 항상 1개: 세션·번역 캐시·요청 제한이 프로세스 메모리에 있다 (여러 개면 서로 다른 값).
- 앱 PC 가 접속할 주소(같은 와이파이의 이 PC IP)를 출력한다.
- API 키 값은 출력하지 않는다 (있음/없음만).
"""

import argparse
import importlib.util
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.core.config import Settings  # noqa: E402
from app.services.network import lan_ip  # noqa: E402

OK, WARN, FAIL = "✅", "⚠️", "❌"


def installed(module: str) -> bool:
    return importlib.util.find_spec(module) is not None


def preflight(settings: Settings, env_exists: bool) -> list[tuple[str, str, str]]:
    """(상태, 항목, 설명) 목록. FAIL 이 있으면 시연에 쓸 수 없다."""
    checks: list[tuple[str, str, str]] = []
    add = checks.append

    if env_exists:
        add((OK, ".env", "있음"))
    else:
        add((WARN, ".env", "없음 → 기본값(mock)으로 뜬다. cp .env.example .env 후 수정"))

    if settings.mock_mode:
        add((WARN, "MOCK_MODE", "true → 고정 응답. 시연은 false 로"))
        return checks + [(OK, "엔진", "mock 모드라 OCR·번역·음성 인식 점검 생략")]
    add((OK, "MOCK_MODE", "false"))

    if settings.ocr_engine == "paddleocr":
        if installed("paddleocr"):
            add((OK, "OCR", f"PaddleOCR ({settings.ocr_det_model})"))
        else:
            add((FAIL, "OCR", "paddleocr 미설치 → uv sync --group ocr --group stt"))
    elif settings.ocr_engine == "mock":
        add((WARN, "OCR", "OCR_ENGINE=mock → 고정 응답"))
    else:
        add((FAIL, "OCR", f"알 수 없는 OCR_ENGINE: {settings.ocr_engine}"))

    provider = settings.translator_provider
    keys = {"deepl": settings.deepl_api_key, "openai": settings.openai_api_key}
    if provider == "mock":
        add((WARN, "번역", "TRANSLATOR_PROVIDER=mock → 고정 응답"))
    elif provider in keys:
        if keys[provider]:
            add((OK, "번역", f"{provider} (키 있음, 실제 확인은 서버 시작 때 /health)"))
        else:
            add((FAIL, "번역", f"{provider.upper()}_API_KEY 가 비어 있음"))
    else:
        add((FAIL, "번역", f"알 수 없는 TRANSLATOR_PROVIDER: {provider}"))

    # 음성 자막은 선택 기능이라 없어도 실패로 보지 않는다
    if not settings.enable_audio_stream:
        add((OK, "음성 자막", "꺼짐 (ENABLE_AUDIO_STREAM=false, 범위 밖 선택 기능)"))
    elif settings.stt_engine == "whisper":
        if installed("faster_whisper"):
            add((OK, "음성 인식", f"Whisper {settings.stt_model}"))
        else:
            add((WARN, "음성 인식", "faster-whisper 미설치 → 음성 자막만 꺼진다 (--group stt)"))
    elif settings.stt_engine == "mock":
        add((WARN, "음성 인식", "STT_ENGINE=mock → 고정 응답"))
    return checks


def overlay_hint(port: int, ip: str | None, allow_remote: bool) -> str:
    """자막 웹 주소 안내 (#51). <세션ID> 는 앱이 /stream·/audio-stream 에 보내는 sessionId."""
    lines = [
        f"  자막:   http://localhost:{port}/overlay/<세션ID>  (OBS 브라우저 소스, docs/overlay.md)"
    ]
    if allow_remote and ip:
        lines.append(f"          http://{ip}:{port}/overlay/<세션ID>  (OVERLAY_ALLOW_REMOTE=true)")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Albino 시연 서버 실행")
    ap.add_argument("--host", default="0.0.0.0", help="0.0.0.0 = 같은 네트워크의 다른 PC 도 접속")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--offline", action="store_true", help="모델을 내려받지 않고 미리 받은 것만")
    ap.add_argument("--check", action="store_true", help="점검만 하고 끝낸다")
    ap.add_argument(
        "--forwarded-allow-ips",
        default=os.environ.get("FORWARDED_ALLOW_IPS", "127.0.0.1"),
        help="X-Forwarded-For 를 믿을 프록시 IP (쉼표로 여러 개). 학교 서버처럼 프록시 뒤에서 "
        "실제 클라이언트 IP 로 요청 제한을 세려면 프록시 IP 를 넣는다 (#92). 기본 127.0.0.1",
    )
    args = ap.parse_args(argv)

    os.chdir(ROOT)  # .env 는 현재 폴더 기준으로 읽힌다
    if args.offline:
        # Whisper(huggingface) 는 캐시만 본다. PaddleOCR 은 원래 모델 서버 확인을 건너뛴다
        os.environ["HF_HUB_OFFLINE"] = "1"

    settings = Settings()
    checks = preflight(settings, (ROOT / ".env").exists())
    print("\n시연 서버 점검")
    for status, item, detail in checks:
        print(f"  {status} {item}: {detail}")
    failed = any(status == FAIL for status, _, _ in checks)

    ip = lan_ip()
    print("\n접속 주소")
    print(f"  이 PC:  http://localhost:{args.port}/api/v1/health")
    if ip and args.host == "0.0.0.0":
        print(f"  앱 PC:  http://{ip}:{args.port}  (같은 와이파이, 방화벽 허용 필요)")
    elif args.host != "0.0.0.0":
        print(f"  앱 PC:  --host {args.host} 라서 다른 PC 에서는 접속할 수 없다")
    else:
        print("  앱 PC:  네트워크에 연결되어 있지 않다")
    print(overlay_hint(args.port, ip, settings.overlay_allow_remote))

    if args.check:
        return 1 if failed else 0
    if failed:
        print("\n❌ 항목을 고친 뒤 다시 실행하세요. (점검을 무시하려면 uvicorn 을 직접 실행)")
        return 1

    import uvicorn

    print(flush=True)  # 로그 파일로 보낼 때도 점검 결과가 먼저 남게
    uvicorn.run(
        "app.main:app",
        host=args.host,
        port=args.port,
        workers=1,
        log_level="info",
        # 프록시가 넘긴 실제 IP 는 정한 프록시에서 온 것만 믿는다 (#92).
        # 아무 데서나 믿으면 IP 를 속여 요청 제한을 피할 수 있다
        proxy_headers=True,
        forwarded_allow_ips=args.forwarded_allow_ips,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
