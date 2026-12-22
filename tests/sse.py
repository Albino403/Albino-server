"""SSE 테스트 도우미: 끝나지 않는 이벤트 응답을 ASGI 로 직접 불러 읽는다.

TestClient 는 응답이 끝날 때까지 기다리므로 SSE 에 쓸 수 없다. 여기서는 연결해 둔 채로
ready() 가 참이 되면 action() 을 하고, 본문에 until 이 나오면 연결을 끊는다.
"""

import asyncio
from collections.abc import Callable


async def read_sse(
    app,
    path: str,
    client: tuple[str, int],
    ready: Callable[[], bool],
    action: Callable[[], object],
    until: bytes,
) -> tuple[int, dict[bytes, bytes], str]:
    """반환: (상태 코드, 헤더, 본문)."""
    disconnect = asyncio.Event()
    found = asyncio.Event()
    sent: list[dict] = []
    body = bytearray()

    async def receive() -> dict:
        if not sent:
            return {"type": "http.request", "body": b"", "more_body": False}
        await disconnect.wait()
        return {"type": "http.disconnect"}

    async def send(message: dict) -> None:
        sent.append(message)
        body.extend(message.get("body", b""))
        if until in body:
            found.set()

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "root_path": "",
        "headers": [(b"host", b"localhost")],
        "client": client,
        "server": ("127.0.0.1", 8000),
        "app": app,
    }
    task = asyncio.create_task(app(scope, receive, send))
    for _ in range(200):
        if ready():
            break
        await asyncio.sleep(0.01)
    action()
    await asyncio.wait_for(found.wait(), 2)
    disconnect.set()
    await asyncio.wait_for(task, 2)
    start = sent[0]
    return start["status"], dict(start["headers"]), body.decode()
