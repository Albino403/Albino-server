"""캡처 프레임 처리: 업로드 → (같은 프레임이면 생략) → 디코딩 → OCR → 저신뢰 제거 → changed 표시."""

import asyncio
import logging
import time
from dataclasses import dataclass

from fastapi import UploadFile
from fastapi.concurrency import run_in_threadpool

from app.core.config import Settings
from app.core.errors import AppError
from app.schemas.common import BBox
from app.schemas.ocr import OcrBlock
from app.services.image import decode_image, frame_hash, read_upload
from app.services.ocr import OcrEngine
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


async def recognize_frame(
    settings: Settings,
    engine: OcrEngine,
    sessions: SessionStore,
    image: UploadFile,
    session_id: str | None,
    min_confidence: float | None,
) -> FrameResult:
    data = await read_upload(image, settings.max_image_bytes)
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
    start = time.perf_counter()
    try:
        lines = await asyncio.wait_for(
            run_in_threadpool(engine.recognize, decoded), settings.ocr_timeout_seconds
        )
    except TimeoutError as exc:
        # 스레드 안의 OCR 은 멈출 수 없어 끝까지 돈다. 응답만 먼저 돌려준다
        logger.warning("ocr timeout after %.1fs", settings.ocr_timeout_seconds)
        raise AppError(
            504, "TIMEOUT", f"OCR took longer than {settings.ocr_timeout_seconds}s"
        ) from exc
    ocr_ms = int((time.perf_counter() - start) * 1000)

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
    return FrameResult(
        skipped=False,
        image_width=decoded.width,
        image_height=decoded.height,
        blocks=blocks,
        decode_ms=decode_ms,
        ocr_ms=ocr_ms,
    )
