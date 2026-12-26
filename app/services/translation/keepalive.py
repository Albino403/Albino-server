"""번역기 연결 유지 (#121, #123).

DeepL 은 25~30초 동안 요청이 없으면 연결을 끊는다. 그 뒤 첫 번역은 새 연결(TLS)을 맺느라
약 1.1초가 걸려 번역 제한 시간(1초)을 넘기고, 그 화면의 문장은 원문으로 남는다.
서버가 켜져 있는 동안 항상 짧은 주기로 가벼운 호출을 보내 연결을 살려 둔다.
처음엔 최근 5분 안에 번역했을 때만 보냈는데, 서버를 켜 두고 5분 넘게 기다린 뒤
첫 번역이 같은 이유로 빠져서 항상 보내도록 바꿨다 (#123).
"""

import asyncio
import logging

logger = logging.getLogger("albino.translation")

# 연결 유지 호출 하나의 제한 시간
PING_TIMEOUT_SECONDS = 5.0


async def keep_translator_alive(translator: object, interval: float) -> None:
    """interval 초마다 translator.keep_alive() 를 부른다.

    keep_alive 가 없는 번역기(mock, OpenAI)나 interval <= 0 이면 바로 끝난다.
    호출이 실패해도 계속한다. 로그는 실패가 시작될 때와 회복될 때만 남긴다
    (네트워크가 끊긴 동안 15초마다 같은 경고가 쌓이지 않게).
    서버를 끌 때 작업을 취소하면 멈춘다.
    """
    ping = getattr(translator, "keep_alive", None)
    if ping is None or interval <= 0:
        return
    failing = False
    while True:
        await asyncio.sleep(interval)
        # asyncio.wait_for 는 3.11 에서 호출이 끝나는 순간 들어온 취소를 삼킬 수 있어
        # (서버 종료가 멈춤) asyncio.timeout 을 쓴다
        try:
            async with asyncio.timeout(PING_TIMEOUT_SECONDS):
                await ping()
        except Exception as exc:  # noqa: BLE001 - 연결 유지 실패는 로그만 남기고 계속
            if not failing:
                logger.warning("translator keep-alive failed: %s", type(exc).__name__)
            failing = True
            continue
        if failing:
            logger.info("translator keep-alive recovered")
        failing = False
