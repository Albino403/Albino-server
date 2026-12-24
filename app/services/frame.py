"""캡처 프레임 처리: 이미지 바이트 → (같은 프레임이면 생략) → 디코딩 → OCR → 저신뢰 제거."""

import asyncio
import logging
import time
from dataclasses import dataclass, field
from functools import partial

from fastapi.concurrency import run_in_threadpool

from app.core.config import Settings
from app.core.errors import AppError
from app.schemas.common import BBox
from app.schemas.ocr import OcrBlock
from app.services.image import decode_image, frame_hash
from app.services.language import detect_language
from app.services.ocr import OcrEngine
from app.services.ocr.gate import OcrGate, OcrQueueTimeout
from app.services.ocr.geometry import bbox_polygon
from app.services.session import SessionStore

logger = logging.getLogger("albino.frame")


@dataclass
class FrameResult:
    skipped: bool
    image_width: int
    image_height: int
    # skipped 이면 직전 프레임의 문장(changed=False), 아니면 이번 OCR 결과
    blocks: list[OcrBlock]
    decode_ms: int
    ocr_ms: int
    # 직전 프레임에 있었고 이번에는 사라진 문장 (예: 앞 대사). 번역 문맥으로 쓴다 (TRN-04)
    previous_texts: list[str] = field(default_factory=list)


def _timed_recognize(engine: OcrEngine, image) -> tuple[list, float]:
    """스레드 안에서 OCR 하고 걸린 시간(초)도 돌려준다."""
    start = time.perf_counter()
    lines = engine.recognize(image)
    return lines, time.perf_counter() - start


async def recognize_frame(
    settings: Settings,
    engine: OcrEngine,
    sessions: SessionStore,
    data: bytes,
    session_id: str | None,
    min_confidence: float | None,
    gate: OcrGate | None = None,
) -> FrameResult:
    """data 는 형식·크기 검사를 마친 이미지 바이트 (read_upload 또는 check_image_bytes).

    gate: OCR 차례 관리 (#106). 있으면 OCR 을 한 번에 하나만 돌리고,
          기다린 시간도 제한 시간에 넣는다.
    """
    digest = frame_hash(data)
    previous = sessions.get(session_id) if session_id else None

    # OCR-05: 직전 프레임과 같은 이미지면 디코딩·OCR 생략
    if session_id and previous and previous.frame_hash == digest:
        sessions.touch(session_id)
        logger.info("ocr skipped: same frame (session=%s)", session_id)
        return FrameResult(
            skipped=True,
            image_width=previous.image_width,
            image_height=previous.image_height,
            blocks=[b.model_copy(update={"changed": False}) for b in previous.blocks],
            decode_ms=0,
            ocr_ms=0,
        )

    decoded, decode_ms = decode_image(data)
    timeout = settings.ocr_timeout_seconds
    try:
        if gate is not None:
            lines, ocr_seconds = await gate.run(partial(_timed_recognize, engine, decoded), timeout)
        else:
            lines, ocr_seconds = await asyncio.wait_for(
                run_in_threadpool(_timed_recognize, engine, decoded), timeout
            )
    except OcrQueueTimeout as exc:
        # 앞 OCR 이 끝나지 않아 차례가 오지 않았다. 이 프레임의 OCR 은 시작하지 않았다
        logger.warning("ocr busy: waited %.1fs for previous OCR", timeout)
        raise AppError(504, "TIMEOUT", f"OCR busy: waited {timeout:g}s for previous OCR") from exc
    except TimeoutError as exc:
        # 스레드 안의 OCR 은 멈출 수 없어 끝까지 돈다. 응답만 먼저 돌려준다
        logger.warning("ocr timeout after %.1fs", settings.ocr_timeout_seconds)
        raise AppError(
            504, "TIMEOUT", f"OCR took longer than {settings.ocr_timeout_seconds}s"
        ) from exc
    # 차례를 기다린 시간은 빼고 OCR 자체 시간만 (ocrMs·메트릭). 기다린 시간은 totalMs 에 들어간다
    ocr_ms = int(ocr_seconds * 1000)

    # OCR-04: 직전 결과에 없던 문장만 changed. 세션이 없으면 전부 새 문장
    previous_texts = previous.texts if previous else set()
    threshold = settings.ocr_min_confidence if min_confidence is None else min_confidence
    blocks = [
        OcrBlock(
            id=f"b{i}",
            text=line.text,
            confidence=line.confidence,
            bbox=BBox(x=line.bbox[0], y=line.bbox[1], width=line.bbox[2], height=line.bbox[3]),
            changed=line.text not in previous_texts,
            language=detect_language(line.text),
            polygon=[list(p) for p in (line.polygon or bbox_polygon(line.bbox))],
            angle=line.angle,
        )
        for i, line in enumerate((ln for ln in lines if ln.confidence >= threshold), start=1)
    ]

    if session_id:
        changed = sum(b.changed for b in blocks)
        logger.info(
            "ocr done: %d blocks, %d changed, %dms (session=%s)",
            len(blocks),
            changed,
            ocr_ms,
            session_id,
        )
        sessions.update(session_id, digest, decoded.width, decoded.height, blocks)
    current = {b.text for b in blocks}
    gone = [b.text for b in previous.blocks if b.text not in current] if previous else []
    return FrameResult(
        skipped=False,
        image_width=decoded.width,
        image_height=decoded.height,
        blocks=blocks,
        decode_ms=decode_ms,
        ocr_ms=ocr_ms,
        previous_texts=gone,
    )
