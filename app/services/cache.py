from collections import OrderedDict
from threading import Lock


class TranslationCache:
    """서버 메모리 LRU 캐시. 키: (원문, 원본 언어, 목표 언어, 모드). (TRN-05)"""

    def __init__(self, max_size: int) -> None:
        self._max_size = max_size
        self._data: OrderedDict[tuple[str, str, str, str], str] = OrderedDict()
        self._lock = Lock()

    @staticmethod
    def key(text: str, source: str, target: str, mode: str) -> tuple[str, str, str, str]:
        return (text, source, target, mode)

    def get(self, key: tuple[str, str, str, str]) -> str | None:
        with self._lock:
            value = self._data.get(key)
            if value is not None:
                self._data.move_to_end(key)
            return value

    def set(self, key: tuple[str, str, str, str], value: str) -> None:
        with self._lock:
            self._data[key] = value
            self._data.move_to_end(key)
            while len(self._data) > self._max_size:
                self._data.popitem(last=False)

    def __len__(self) -> int:
        return len(self._data)
