import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.main import create_app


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
