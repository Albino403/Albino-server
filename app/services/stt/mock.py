class MockSpeechRecognizer:
    """Flutter 선행 연동용 고정 응답. 소리가 들어오면 항상 같은 문장을 돌려준다."""

    name = "mock"

    @property
    def ready(self) -> bool:
        return True

    def transcribe(self, pcm: bytes, sample_rate: int, language: str) -> str:
        return "Welcome, adventurer!" if pcm else ""
