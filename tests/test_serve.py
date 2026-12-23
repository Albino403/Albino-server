"""시연 서버 실행·모델 미리 받기 스크립트 (#36). 서버를 실제로 띄우지 않는다."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import prefetch_models  # noqa: E402
import serve  # noqa: E402

from app.core.config import Settings  # noqa: E402


def statuses(checks):
    return {item: status for status, item, _ in checks}


def real(**kw) -> Settings:
    base = dict(mock_mode=False, ocr_engine="mock", translator_provider="mock", stt_engine="mock")
    return Settings(**{**base, **kw})


def test_mock_mode_is_warning_only():
    checks = serve.preflight(Settings(mock_mode=True), env_exists=True)
    assert statuses(checks)["MOCK_MODE"] == serve.WARN
    assert serve.FAIL not in statuses(checks).values()


def test_missing_env_is_warning():
    assert statuses(serve.preflight(real(), env_exists=False))[".env"] == serve.WARN


@pytest.mark.parametrize("provider", ["deepl", "openai"])
def test_missing_api_key_fails(provider):
    checks = serve.preflight(real(translator_provider=provider), env_exists=True)
    assert statuses(checks)["번역"] == serve.FAIL


def test_api_key_value_is_never_printed():
    secret = "fake-secret-value-for-test"
    checks = serve.preflight(real(translator_provider="openai", openai_api_key=secret), True)
    assert statuses(checks)["번역"] == serve.OK
    assert all(secret not in detail for _, _, detail in checks)


def test_unknown_engines_fail():
    checks = serve.preflight(real(ocr_engine="tesseract", translator_provider="papago"), True)
    assert statuses(checks)["OCR"] == serve.FAIL
    assert statuses(checks)["번역"] == serve.FAIL


def test_missing_optional_stt_is_only_warning(monkeypatch):
    monkeypatch.setattr(serve, "installed", lambda module: module != "faster_whisper")
    checks = serve.preflight(real(stt_engine="whisper"), True)
    assert statuses(checks)["음성 인식"] == serve.WARN


def test_disabled_audio_stream_skips_stt_check(monkeypatch):
    monkeypatch.setattr(serve, "installed", lambda module: module != "faster_whisper")
    checks = serve.preflight(real(stt_engine="whisper", enable_audio_stream=False), True)
    assert statuses(checks)["음성 자막"] == serve.OK
    assert "음성 인식" not in statuses(checks)


def test_prefetch_stt_skipped_when_audio_stream_disabled(capsys):
    settings = Settings(stt_engine="whisper", enable_audio_stream=False)
    assert prefetch_models.prefetch_stt(settings) is True
    assert "ENABLE_AUDIO_STREAM" in capsys.readouterr().out


def test_missing_paddleocr_fails(monkeypatch):
    monkeypatch.setattr(serve, "installed", lambda module: False)
    checks = serve.preflight(real(ocr_engine="paddleocr"), True)
    assert statuses(checks)["OCR"] == serve.FAIL


def test_lan_ip_is_none_or_private_looking():
    ip = serve.lan_ip()
    assert ip is None or (ip.count(".") == 3 and not ip.startswith("127."))


def test_check_mode_exit_code(monkeypatch, capsys):
    monkeypatch.setenv("MOCK_MODE", "false")
    monkeypatch.setenv("OCR_ENGINE", "mock")
    monkeypatch.setenv("STT_ENGINE", "mock")
    monkeypatch.setenv("TRANSLATOR_PROVIDER", "deepl")
    monkeypatch.setenv("DEEPL_API_KEY", "")
    assert serve.main(["--check"]) == 1
    monkeypatch.setenv("TRANSLATOR_PROVIDER", "mock")
    assert serve.main(["--check", "--port", "9999"]) == 0
    assert "http://localhost:9999/api/v1/health" in capsys.readouterr().out


def test_offline_flag_sets_hf_offline(monkeypatch):
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    monkeypatch.setenv("MOCK_MODE", "true")
    serve.main(["--check", "--offline"])
    import os

    assert os.environ["HF_HUB_OFFLINE"] == "1"
    monkeypatch.delenv("HF_HUB_OFFLINE")


def test_prefetch_skips_everything():
    assert prefetch_models.main(["--skip-ocr", "--skip-stt"]) == 0


def test_prefetch_stt_skipped_when_not_whisper(capsys):
    assert prefetch_models.prefetch_stt(Settings(stt_engine="mock")) is True
    assert "건너뜀" in capsys.readouterr().out


def test_overlay_hint_is_local_only_by_default():
    hint = serve.overlay_hint(8000, "192.168.0.5", allow_remote=False)
    assert "http://localhost:8000/overlay/<세션ID>" in hint
    assert "192.168.0.5" not in hint


def test_overlay_hint_shows_lan_address_when_allowed():
    hint = serve.overlay_hint(8000, "192.168.0.5", allow_remote=True)
    assert "http://192.168.0.5:8000/overlay/<세션ID>" in hint


def _run_and_capture(monkeypatch, argv):
    import uvicorn

    calls = {}
    monkeypatch.setattr(uvicorn, "run", lambda *a, **kw: calls.update(kw))
    monkeypatch.setenv("MOCK_MODE", "true")
    monkeypatch.setenv("OCR_ENGINE", "mock")
    monkeypatch.setenv("STT_ENGINE", "mock")
    monkeypatch.setenv("TRANSLATOR_PROVIDER", "mock")
    assert serve.main(argv) == 0
    return calls


def test_proxy_ips_default_trusts_only_localhost(monkeypatch):
    monkeypatch.delenv("FORWARDED_ALLOW_IPS", raising=False)
    calls = _run_and_capture(monkeypatch, [])
    assert calls["proxy_headers"] is True
    assert calls["forwarded_allow_ips"] == "127.0.0.1"


def test_proxy_ips_from_env_and_flag(monkeypatch):
    monkeypatch.setenv("FORWARDED_ALLOW_IPS", "10.0.0.1")
    assert _run_and_capture(monkeypatch, [])["forwarded_allow_ips"] == "10.0.0.1"
    calls = _run_and_capture(monkeypatch, ["--forwarded-allow-ips", "10.0.0.2,10.0.0.3"])
    assert calls["forwarded_allow_ips"] == "10.0.0.2,10.0.0.3"
