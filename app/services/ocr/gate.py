"""OCR 을 한 번에 하나만 돌리는 차례 관리 (#106).

OCR 은 CPU 를 거의 다 쓰는 무거운 작업이다. 여러 요청의 OCR 이 동시에 돌면 서로 CPU 를 나눠 써서
모두 느려지고, 그래서 또 시간 초과가 나는 악순환이 생긴다. 특히 시간 초과가 나도 스레드 안의 OCR 은
멈출 수 없어 끝까지 돌기 때문에, 요청이 계속 오면 끝나지 않은 작업이 쌓인다.

OcrGate 는:
- OCR 을 한 번에 하나만 돌리고, 나머지는 차례를 기다리게 한다
- 기다린 시간도 제한 시간에 넣는다 (요청 하나가 쓰는 시간은 늘 timeout 이하)
- 시간 초과로 응답을 먼저 돌려줘도, 돌던 OCR 이 **실제로 끝날 때까지** 다음 차례를 주지 않는다
"""

import asyncio
from collections.abc import Callable
from typing import TypeVar

from fastapi.concurrency import run_in_threadpool

T = TypeVar("T")


class OcrQueueTimeout(TimeoutError):
    """차례를 기다리다 제한 시간이 끝났다 (OCR 은 시작하지 않았다)."""


class OcrGate:
    def __init__(self) -> None:
        self._lock = asyncio.Lock()

    @property
    def busy(self) -> bool:
        """지금 OCR 이 돌고 있는지 (시간 초과로 버려진 작업 포함)."""
        return self._lock.locked()

    async def run(self, fn: Callable[[], T], timeout: float) -> T:
        """차례가 오면 fn 을 스레드에서 돌린다.

        차례를 못 받으면 OcrQueueTimeout, 돌다가 제한 시간을 넘으면 TimeoutError.
        fn 의 오류는 그대로 올라간다.
        """
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        try:
            await asyncio.wait_for(self._lock.acquire(), timeout)
        except TimeoutError as exc:
            raise OcrQueueTimeout(f"waited {timeout:g}s for another OCR to finish") from exc

        remaining = deadline - loop.time()
        if remaining <= 0:
            self._lock.release()
            raise OcrQueueTimeout(f"waited {timeout:g}s for another OCR to finish")

        task = asyncio.ensure_future(run_in_threadpool(fn))
        try:
            # shield: 시간 초과·연결 끊김으로 기다림을 그만둬도 스레드 작업은 계속 돈다
            # (스레드는 밖에서 멈출 수 없다)
            return await asyncio.wait_for(asyncio.shield(task), remaining)
        finally:
            if task.done():
                self._release(task)
            else:
                # 응답은 먼저 돌려주고, 차례는 OCR 이 실제로 끝난 뒤에 넘긴다
                task.add_done_callback(self._release)

    def _release(self, task: asyncio.Future) -> None:
        if not task.cancelled():
            task.exception()  # 버려진 작업의 오류를 꺼내 "never retrieved" 경고를 막는다
        self._lock.release()
