from collections import OrderedDict
from threading import Lock

CacheKey = tuple[str, str, str, str, str]


class TranslationCache:
    """서버 메모리 LRU 캐시. 키: (원문, 원본 언어, 목표 언어, 모드, 용어집 표시). (TRN-05)

    용어집 표시(variant)는 그 문장에 실제로 쓰인 사용자 용어집 항목의 지문이다 (TRN-08).
    용어집 단어가 없는 문장은 빈 문자열이라 용어집이 달라도 캐시를 함께 쓴다.
    """

    def __init__(self, max_size: int) -> None:
        self._max_size = max_size
        self._data: OrderedDict[CacheKey, str] = OrderedDict()
        self._lock = Lock()

    @staticmethod
    def key(text: str, source: str, target: str, mode: str, variant: str = "") -> CacheKey:
        return (text, source, target, mode, variant)

    def get(self, key: CacheKey) -> str | None:
        with self._lock:
            value = self._data.get(key)
            if value is not None:
                self._data.move_to_end(key)
            return value

    def set(self, key: CacheKey, value: str) -> None:
        with self._lock:
            self._data[key] = value
            self._data.move_to_end(key)
            while len(self._data) > self._max_size:
                self._data.popitem(last=False)

    def __len__(self) -> int:
        return len(self._data)
