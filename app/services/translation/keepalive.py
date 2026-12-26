"""번역기 연결 유지 (#121).

DeepL 은 25~30초 동안 요청이 없으면 연결을 끊는다. 그 뒤 첫 번역은 새 연결(TLS)을 맺느라
약 1.1초가 걸려 번역 제한 시간(1초)을 넘기고, 그 화면의 문장은 원문으로 남는다.
최근에 번역을 쓴 동안만 짧은 주기로 가벼운 호출을 보내 연결을 살려 둔다.
"""

import asyncio
import logging
import time
from collections.abc import Callable

logger = logging.getLogger("albino.translation")

# 마지막 번역(없으면 서버 시작)부터 이 시간이 지나면 연결 유지를 쉰다.
# 늘 켜 두는 서버가 아무도 안 쓰는 동안 계속 호출하지 않게 한다
ACTIVE_WINDOW_SECONDS = 300.0
# 연결 유지 호출 하나의 제한 시간
PING_TIMEOUT_SECONDS = 5.0


def is_active(last_used: float | None, started: float, now: float, window: float) -> bool:
    """마지막 번역(없으면 서버 시작)이 window 초 안이면 True."""
    last = started if last_used is None else max(last_used, started)
    return now - last <= window


async def keep_translator_alive(
    translator: object,
    interval: float,
    window: float = ACTIVE_WINDOW_SECONDS,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """interval 초마다, 최근에 번역했으면 translator.keep_alive() 를 부른다.

    keep_alive 가 없는 번역기(mock, OpenAI)나 interval <= 0 이면 바로 끝난다.
    호출이 실패해도 로그만 남기고 계속한다. 서버를 끌 때 작업을 취소하면 멈춘다.
    """
    ping = getattr(translator, "keep_alive", None)
    if ping is None or interval <= 0:
        return
    started = clock()
    while True:
        await asyncio.sleep(interval)
        if not is_active(getattr(translator, "last_used", None), started, clock(), window):
            continue
        # asyncio.wait_for 는 3.11 에서 호출이 끝나는 순간 들어온 취소를 삼킬 수 있어
        # (서버 종료가 멈춤) asyncio.timeout 을 쓴다
        try:
            async with asyncio.timeout(PING_TIMEOUT_SECONDS):
                await ping()
        except Exception as exc:  # noqa: BLE001 - 연결 유지 실패는 로그만 남기고 계속
            logger.warning("translator keep-alive failed: %s", type(exc).__name__)
