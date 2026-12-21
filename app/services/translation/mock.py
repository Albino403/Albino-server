_FIXED = {
    "Welcome, adventurer!": "환영합니다, 모험가님!",
    "ITEM SHOP": "아이템 상점",
}


class MockTranslator:
    """고정 번역 응답. 사전에 없는 문장은 원문을 그대로 돌려준다."""

    provider = "mock"

    @property
    def ready(self) -> bool:
        return True

    async def translate(
        self, texts: list[str], source_language: str, target_language: str, mode: str
    ) -> list[str]:
        return [_FIXED.get(t, t) for t in texts]
