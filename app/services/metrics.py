"""Prometheus 메트릭 (#79). 숫자(요청 수·처리 시간·개수)만 모은다.

- 이미지·문장·세션 ID 는 라벨에 넣지 않는다 (NFR-06, 라벨 종류가 끝없이 늘지 않게).
- 앱마다 자기 CollectorRegistry 를 가진다. 전역 레지스트리를 쓰면 테스트처럼 앱을 여러 번
  만들 때 같은 이름이 중복 등록되어 실패한다.
- 기록은 항상 하고(가볍다), 내보내는 /metrics 만 ENABLE_METRICS 로 연다.
"""

from collections.abc import Iterable

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)

from app.services.translation.service import TranslatedText

# 초 단위. NFR-01 목표(OCR 1초, 전체 3초) 근처를 촘촘하게
LATENCY_BUCKETS = (0.05, 0.1, 0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0, 5.0, 10.0)

UNMATCHED_ROUTE = "unmatched"

__all__ = ["CONTENT_TYPE_LATEST", "LATENCY_BUCKETS", "Metrics", "UNMATCHED_ROUTE"]


class Metrics:
    def __init__(self) -> None:
        self.registry = CollectorRegistry()
        r = self.registry
        self.http_requests = Counter(
            "albino_http_requests",
            "HTTP 요청 수 (route 는 경로 템플릿, 예: /overlay/{session_id})",
            ["method", "route", "status"],
            registry=r,
        )
        self.http_duration = Histogram(
            "albino_http_request_duration_seconds",
            "HTTP 요청 처리 시간 (응답 헤더를 보낼 때까지)",
            ["method", "route"],
            buckets=LATENCY_BUCKETS,
            registry=r,
        )
        self.frames = Counter(
            "albino_frames",
            "처리한 프레임 수. skipped=true 는 직전 프레임과 같아 OCR 을 생략한 프레임 (OCR-05)",
            ["skipped"],
            registry=r,
        )
        self.ocr_duration = Histogram(
            "albino_ocr_duration_seconds",
            "프레임 하나의 OCR 시간 (생략한 프레임은 넣지 않는다)",
            buckets=LATENCY_BUCKETS,
            registry=r,
        )
        self.translate_duration = Histogram(
            "albino_translate_duration_seconds",
            "요청 하나의 번역 시간 (캐시·재시도 포함)",
            buckets=LATENCY_BUCKETS,
            registry=r,
        )
        self.screen_duration = Histogram(
            "albino_screen_duration_seconds",
            "화면 번역 한 프레임의 서버 처리 시간 (디코딩 + OCR + 번역, NFR-01)",
            buckets=LATENCY_BUCKETS,
            registry=r,
        )
        self.translations = Counter(
            "albino_translations",
            "번역한 문장 수. result: cached(캐시) | translated(번역기 호출) | failed(실패)",
            ["result"],
            registry=r,
        )
        self.translation_errors = Counter(
            "albino_translation_errors",
            "번역 실패 문장 수 (오류 코드별, 예: TIMEOUT, PROVIDER_UNAVAILABLE)",
            ["code"],
            registry=r,
        )
        self.websockets = Gauge(
            "albino_websocket_connections",
            "열려 있는 WebSocket 연결 수",
            ["path"],
            registry=r,
        )
        self.engine_ready = Gauge(
            "albino_engine_ready",
            "엔진 준비 상태 (1 준비됨, 0 사용 불가)",
            ["component", "name"],
            registry=r,
        )
        self.cache_entries = Gauge(
            "albino_translation_cache_entries",
            "번역 캐시에 들어 있는 문장 수",
            registry=r,
        )
        self.sessions = Gauge(
            "albino_sessions",
            "메모리에 있는 세션 수",
            registry=r,
        )

    def observe_request(self, method: str, route: str, status: int, seconds: float) -> None:
        self.http_requests.labels(method, route, str(status)).inc()
        self.http_duration.labels(method, route).observe(seconds)

    def observe_frame(self, skipped: bool, ocr_ms: int) -> None:
        self.frames.labels("true" if skipped else "false").inc()
        if not skipped:
            self.ocr_duration.observe(ocr_ms / 1000)

    def observe_translations(self, results: Iterable[TranslatedText], translate_ms: int) -> None:
        results = list(results)
        if not results:
            return
        self.translate_duration.observe(translate_ms / 1000)
        for r in results:
            if r.error:
                self.translations.labels("failed").inc()
                self.translation_errors.labels(r.error).inc()
            elif r.cached:
                self.translations.labels("cached").inc()
            else:
                self.translations.labels("translated").inc()

    def observe_screen(self, total_ms: int) -> None:
        self.screen_duration.observe(total_ms / 1000)

    def set_engines(self, ready: Iterable[tuple[str, str, bool]]) -> None:
        """(component, name, ready) 목록으로 엔진 상태를 갱신한다."""
        self.engine_ready.clear()
        for component, name, ok in ready:
            self.engine_ready.labels(component, name).set(1 if ok else 0)

    def render(self) -> bytes:
        return generate_latest(self.registry)
