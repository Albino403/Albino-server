"""PaddleOCR 엔진. 설치: uv sync --group ocr"""

import logging
import os
import threading

import numpy as np
from PIL.Image import Image, Resampling

from app.services.ocr.base import OcrLine
from app.services.ocr.grouping import group_lines

# 모델 서버 연결 확인(수 초)을 건너뛴다. 모델이 없으면 첫 실행 때 내려받는다.
os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")

logger = logging.getLogger("albino.ocr")


class PaddleOcrEngine:
    name = "paddleocr"

    def __init__(
        self,
        det_model: str = "PP-OCRv6_small_det",
        rec_model: str = "PP-OCRv6_small_rec",
        max_side: int = 0,
        textline_orientation: bool = True,
    ) -> None:
        """max_side > 0 이면 긴 변을 max_side 로 축소해서 인식한다 (좌표는 원본 기준).

        textline_orientation: 글자 줄마다 0/180도 방향을 판별해 뒤집힌 글자도 읽는다 (OCR-08).
        """
        from paddleocr import PaddleOCR  # 무거운 import 라 생성 시점에만

        self.det_model = det_model
        self.rec_model = rec_model
        self.max_side = max_side
        self.textline_orientation = textline_orientation
        self._lock = threading.Lock()  # Paddle predictor 는 동시 호출에 안전하지 않다
        self._ocr = PaddleOCR(
            text_detection_model_name=det_model,
            text_recognition_model_name=rec_model,
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=textline_orientation,
        )
        logger.info(
            "PaddleOCR loaded (det=%s, rec=%s, max_side=%s, orientation=%s)",
            det_model,
            rec_model,
            max_side,
            textline_orientation,
        )

    @property
    def ready(self) -> bool:
        return True

    def recognize(self, image: Image) -> list[OcrLine]:
        scale = 1.0
        if self.max_side and max(image.size) > self.max_side:
            scale = self.max_side / max(image.size)
            image = image.resize(
                (round(image.width * scale), round(image.height * scale)), Resampling.BILINEAR
            )

        bgr = np.asarray(image.convert("RGB"))[:, :, ::-1]
        with self._lock:
            result = self._ocr.predict(bgr)[0]

        lines = []
        for text, score, box in zip(
            result["rec_texts"], result["rec_scores"], result["rec_boxes"], strict=True
        ):
            text = text.strip()
            if not text:
                continue
            x0, y0, x1, y1 = (round(float(v) / scale) for v in box)
            lines.append(
                OcrLine(text=text, confidence=float(score), bbox=(x0, y0, x1 - x0, y1 - y0))
            )
        return group_lines(lines)
