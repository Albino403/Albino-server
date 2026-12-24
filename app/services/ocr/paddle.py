"""PaddleOCR 엔진. 설치: uv sync --group ocr"""

import logging
import os
import threading

import numpy as np
from PIL.Image import Image, Resampling

from app.services.ocr.base import OcrLine
from app.services.ocr.geometry import merge_polygons, polygon_angle, polygon_bbox
from app.services.ocr.grouping import group_lines
from app.services.ocr.scaling import shrink_scale

# 모델 서버 연결 확인(수 초)을 건너뛴다. 모델이 없으면 첫 실행 때 내려받는다.
os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")

logger = logging.getLogger("albino.ocr")


class PaddleOcrEngine:
    name = "paddleocr"
    # 잘라 낸 영역만 읽어도 결과가 같다 → 바뀐 영역만 OCR 에 쓴다 (#111)
    supports_partial = True

    def __init__(
        self,
        det_model: str = "PP-OCRv6_small_det",
        rec_model: str = "PP-OCRv6_small_rec",
        max_side: int = 0,
        textline_orientation: bool = True,
        enable_mkldnn: bool = False,
        min_scale: float = 0.0,
        rec_batch_size: int = 1,
    ) -> None:
        """max_side > 0 이면 긴 변을 max_side 로 축소해서 인식한다 (좌표는 원본 기준).

        textline_orientation: 글자 줄마다 0/180도 방향을 판별해 뒤집힌 글자도 읽는다 (OCR-08).
        enable_mkldnn: oneDNN CPU 가속. x86 CPU 에서 추론이 실패하는 문제가 있어 기본은 끈다 (#71).
        min_scale: 이 배율보다 작게는 줄이지 않는다. 큰 화면의 작은 글자를 지킨다 (#65). 0 = 끔.
        rec_batch_size: 인식 모델에 한 번에 넣는 줄 수. PaddleOCR 기본(6)보다 1 이 빠르다 (#106).
        """
        from paddleocr import PaddleOCR  # 무거운 import 라 생성 시점에만

        self.det_model = det_model
        self.rec_model = rec_model
        self.max_side = max_side
        self.min_scale = min_scale
        self.textline_orientation = textline_orientation
        self._lock = threading.Lock()  # Paddle predictor 는 동시 호출에 안전하지 않다
        self._ocr = PaddleOCR(
            text_detection_model_name=det_model,
            text_recognition_model_name=rec_model,
            use_doc_orientation_classify=False,
            use_doc_unwarping=False,
            use_textline_orientation=textline_orientation,
            enable_mkldnn=enable_mkldnn,
            text_recognition_batch_size=rec_batch_size,
        )
        logger.info(
            "PaddleOCR loaded (det=%s, rec=%s, max_side=%s, orientation=%s, mkldnn=%s, batch=%s)",
            det_model,
            rec_model,
            max_side,
            textline_orientation,
            enable_mkldnn,
            rec_batch_size,
        )

    @property
    def ready(self) -> bool:
        return True

    def recognize(self, image: Image) -> list[OcrLine]:
        scale = shrink_scale(image.size, self.max_side, self.min_scale)
        if scale < 1.0:
            image = image.resize(
                (round(image.width * scale), round(image.height * scale)), Resampling.BILINEAR
            )

        bgr = np.asarray(image.convert("RGB"))[:, :, ::-1]
        with self._lock:
            result = self._ocr.predict(bgr)[0]

        texts = result["rec_texts"]
        # 방향 판별을 끄면 -1 이 들어 있다. 1 = 180도 뒤집힘
        flips = result.get("textline_orientation_angles")
        if flips is None or len(flips) != len(texts):
            flips = [0] * len(texts)
        lines = []
        for text, score, poly, flip in zip(
            texts, result["rec_scores"], result["rec_polys"], flips, strict=True
        ):
            text = text.strip()
            if not text:
                continue
            points = tuple((round(float(x) / scale), round(float(y) / scale)) for x, y in poly)
            if len(points) != 4:
                # 4점이 아닌 상자(곡선 글자 등)는 똑바른 상자로
                bbox = polygon_bbox(points)
                lines.append(OcrLine(text=text, confidence=float(score), bbox=bbox))
                continue
            angle = polygon_angle(points, flipped=int(flip) == 1)
            polygon = merge_polygons([points], angle)
            lines.append(
                OcrLine(
                    text=text,
                    confidence=float(score),
                    bbox=polygon_bbox(points),
                    polygon=polygon,
                    angle=angle,
                )
            )
        return group_lines(lines)
