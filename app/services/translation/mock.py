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
        self,
        texts: list[str],
        source_language: str,
        target_language: str,
        mode: str,
        context: list[str] | None = None,
        terms: dict[str, str] | None = None,
        glossary: dict[str, str] | None = None,
    ) -> list[str]:
        # 고정 응답이라 mode·context·terms·glossary 는 쓰지 않는다 (Flutter 연동용 계약)
        return [_FIXED.get(t, t) for t in texts]
