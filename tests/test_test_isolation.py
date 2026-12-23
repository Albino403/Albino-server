"""테스트가 로컬 .env 의 실제 엔진·API 키를 읽지 않는지 확인 (#98)."""

import os

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app

# 실제 시연 노트북의 .env 처럼: mock 끔 + 실제 엔진 + 키
REAL_ENV = (
    "MOCK_MODE=false\n"
    "OCR_ENGINE=paddleocr\n"
    "TRANSLATOR_PROVIDER=deepl\n"
    "DEEPL_API_KEY=not-a-real-key\n"
    "OPENAI_API_KEY=not-a-real-key\n"
    "RATE_LIMIT_PER_MINUTE=7\n"
)


def test_settings_ignore_local_env_file(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text(REAL_ENV, encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    # 대조군: 파일을 직접 지정하면 읽힌다 (위 .env 가 유효하다는 확인).
    # MOCK_MODE 등은 conftest 의 환경변수가 .env 보다 우선이라, 덮지 않은 값으로 본다
    assert Settings(_env_file=tmp_path / ".env").rate_limit_per_minute == 7

    settings = Settings()
    assert settings.rate_limit_per_minute == 120
    assert settings.mock_mode is True
    assert settings.translator_provider == "mock"
    assert settings.deepl_api_key == ""
    assert settings.openai_api_key == ""


def test_app_uses_mock_engines_even_with_real_env_file(tmp_path, monkeypatch):
    (tmp_path / ".env").write_text(REAL_ENV, encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    with TestClient(create_app()) as client:
        health = client.get("/api/v1/health").json()

    assert health["mockMode"] is True
    assert health["ocr"]["engine"] == "mock"
    assert health["translator"]["provider"] == "mock"


def test_shell_env_cannot_turn_off_mock():
    # conftest 가 셸 환경변수를 덮어쓴다 (셸에 MOCK_MODE=false 가 있어도)
    assert os.environ["MOCK_MODE"] == "true"
    assert os.environ["DEEPL_API_KEY"] == ""
