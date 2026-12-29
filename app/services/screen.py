"""화면 번역 (OCR + 번역 한 번에). REST /screen-translations 와 WS /stream 이 같이 쓴다."""

import time
from dataclasses import dataclass

from app.core.config import Settings
from app.schemas.screen_translation import ScreenBlock, ScreenTimings, ScreenTranslationResponse
from app.services.cache import TranslationCache
from app.services.frame import recognize_frame
from app.services.language import UNKNOWN
from app.services.metrics import Metrics
from app.services.ocr import OcrEngine
from app.services.ocr.gate import OcrGate
from app.services.session import SessionStore, SessionTerms
from app.services.subtitles import SubtitleHub
from app.services.translation import Translator
from app.services.translation.service import (
    AUTO,
    RetryPolicy,
    translate_auto,
    translate_with_cache,
)


@dataclass
class ScreenServices:
    settings: Settings
    engine: OcrEngine
    translator: Translator
    cache: TranslationCache
    sessions: SessionStore
    subtitles: SubtitleHub | None = None  # 자막 웹 주소로 보낼 곳 (#51)
    metrics: Metrics | None = None  # 처리 시간·결과 기록 (#79)
    ocr_gate: OcrGate | None = None  # OCR 은 한 번에 하나만 (#106)
    korean_engine: OcrEngine | None = None  # 한글을 읽는 엔진 (#139)

    def ocr_for(self, target_language: str, session_id: str | None) -> tuple[OcrEngine, str | None]:
        """번역 언어에 맞는 OCR 엔진과 OCR 세션 키 (#139).

        번역 언어가 한국어가 아니면(일본어) 한국어 화면을 읽어야 하므로 한국어 인식 엔진을 쓴다.
        기본 엔진은 한글을 못 읽고, 한국어 엔진은 일본어를 못 읽는다.
        엔진마다 읽는 글자가 달라, 같은 세션에서 번역 언어를 바꾸면 직전 화면 결과를 섞지 않게
        OCR 세션 키를 나눈다.
        """
        if target_language == "ko" or self.korean_engine is None:
            return self.engine, session_id
        return self.korean_engine, f"{session_id}#ko-ocr" if session_id else None


async def translate_screen(
    svc: ScreenServices,
    data: bytes,
    frame_id: str,
    session_id: str | None,
    source_language: str,
    target_language: str,
    mode: str,
    min_confidence: float | None,
    glossary: dict[str, str] | None = None,
) -> ScreenTranslationResponse:
    """data 는 형식·크기 검사를 마친 이미지 바이트. 언어 검사도 호출하는 쪽에서 한다."""
    start = time.perf_counter()
    engine, ocr_session = svc.ocr_for(target_language, session_id)
    frame = await recognize_frame(
        svc.settings, engine, svc.sessions, data, ocr_session, min_confidence, svc.ocr_gate
    )
    # 같은 프레임(skipped)이어도 직전 문장을 돌려줘 응답 하나로 오버레이를 다시 그릴 수 있게 한다.
    # 번역은 캐시에서 나오므로 외부 호출은 없다.
    blocks = frame.blocks
    texts = [b.text for b in blocks]
    policy = RetryPolicy.from_settings(svc.settings)
    # 번역이 시간 초과·장애여도 504/503 대신 OCR 결과와 캐시 번역은 돌려주고, 못 한 문장만
    # translatedText null + error (#64). 앱은 그 문장의 원문을 유지한다.
    # 세션이 있으면 고유명사 번역을 세션 안에서 일관되게 (TRN-07)
    memory = SessionTerms(svc.sessions, session_id) if session_id else None
    if source_language == AUTO:
        results, translate_ms = await translate_auto(
            svc.translator,
            svc.cache,
            texts,
            [b.language or UNKNOWN for b in blocks],
            svc.settings.supported_source_languages,
            target_language,
            mode,
            policy,
            frame.previous_texts,
            memory,
            glossary,
            keep_original_on_failure=True,
        )
    else:
        results, translate_ms = await translate_with_cache(
            svc.translator,
            svc.cache,
            texts,
            source_language,
            target_language,
            mode,
            policy,
            frame.previous_texts,
            memory,
            glossary,
            keep_original_on_failure=True,
        )
    if session_id and svc.subtitles is not None:
        # 새로 나타난 문장만 자막 페이지로 (skipped 프레임은 changed 가 모두 False)
        for b, r in zip(blocks, results, strict=True):
            if b.changed and r.text:
                svc.subtitles.publish(session_id, "screen", b.text, r.text)
    total_ms = int((time.perf_counter() - start) * 1000)
    if svc.metrics is not None:
        svc.metrics.observe_frame(frame.skipped, frame.ocr_ms)
        svc.metrics.observe_translations(results, translate_ms)
        svc.metrics.observe_screen(total_ms)
    return ScreenTranslationResponse(
        frame_id=frame_id,
        skipped=frame.skipped,
        image_width=frame.image_width,
        image_height=frame.image_height,
        blocks=[
            ScreenBlock(
                id=b.id,
                text=b.text,
                translated_text=r.text,
                confidence=b.confidence,
                bbox=b.bbox,
                changed=b.changed,
                cached=r.cached,
                language=b.language,
                polygon=b.polygon,
                angle=b.angle,
                error=r.error,
            )
            for b, r in zip(blocks, results, strict=True)
        ],
        timings=ScreenTimings(
            decode_ms=frame.decode_ms,
            ocr_ms=frame.ocr_ms,
            translate_ms=translate_ms,
            total_ms=total_ms,
        ),
    )
