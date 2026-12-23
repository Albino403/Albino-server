import io
import os

# 기존 테스트는 선택 기능(음성 자막·낭독 페이지, #66)이 켜진 상태를 검사한다.
# 꺼진 상태(기본값)는 tests/test_optional_features.py 에서 따로 검사한다.
os.environ.setdefault("ENABLE_AUDIO_STREAM", "true")
os.environ.setdefault("ENABLE_READ_PAGE", "true")
# 로컬 .env 에 APP_TOKEN 이 있어도 기존 테스트는 토큰 없이 돈다 (#91). 토큰 검사는 test_app_token.py
os.environ["APP_TOKEN"] = ""
# 테스트는 실제 엔진·외부 API 를 쓰지 않는다 (#98). 셸 환경변수에 실제 값이 있어도 mock 으로 덮는다.
# 실제 엔진 경로를 보는 테스트는 monkeypatch.setenv 나 Settings(...) 인자로 따로 켠다.
TEST_ENV = {
    "MOCK_MODE": "true",
    "OCR_ENGINE": "mock",
    "TRANSLATOR_PROVIDER": "mock",
    "STT_ENGINE": "mock",
    "DEEPL_API_KEY": "",
    "OPENAI_API_KEY": "",
}
os.environ.update(TEST_ENV)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402

# 로컬 .env(실제 키, MOCK_MODE=false 등)를 읽지 않는다 (#98). 설정은 기본값 + 위 환경변수만 쓴다
Settings.model_config["env_file"] = None


@pytest.fixture
def client() -> TestClient:
    with TestClient(create_app()) as c:
        yield c


@pytest.fixture
def png_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (1280, 720), "white").save(buf, format="PNG")
    return buf.getvalue()


@pytest.fixture
def anyio_backend() -> str:
    """@pytest.mark.anyio 테스트는 asyncio 로만 돌린다 (trio 는 쓰지 않는다)."""
    return "asyncio"
