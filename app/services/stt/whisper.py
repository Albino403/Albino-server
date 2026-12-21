"""Whisper 로컬 음성 인식 (faster-whisper, CTranslate2). 설치: uv sync --group stt

모델은 엔진을 만들 때 한 번만 로드한다 (첫 실행 때 내려받음). API 비용 없음.
"""

import logging

import numpy as np

logger = logging.getLogger("albino.stt")


class WhisperRecognizer:
    name = "whisper"

    def __init__(
        self,
        model_size: str = "base.en",
        device: str = "cpu",
        compute_type: str = "int8",
        model: object | None = None,
    ) -> None:
        """model 은 테스트에서 가짜를 넣을 때만 쓴다."""
        if model is None:
            from faster_whisper import WhisperModel  # 무거운 import 라 생성 시점에만

            model = WhisperModel(model_size, device=device, compute_type=compute_type)
            logger.info("whisper model loaded: %s (%s, %s)", model_size, device, compute_type)
        self.model_size = model_size
        self._model = model

    @property
    def ready(self) -> bool:
        return True

    def transcribe(self, pcm: bytes, sample_rate: int, language: str) -> str:
        if not pcm:
            return ""
        if sample_rate != 16000:
            # Whisper 는 16kHz 입력. 앱이 16kHz 로 보내도록 규격에서 정한다 (start.sampleRate)
            raise ValueError("whisper expects 16kHz audio")
        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        segments, _ = self._model.transcribe(
            audio,
            # 영어 전용 모델(.en)은 언어를 넘기지 않는다
            language=None if self.model_size.endswith(".en") else language,
            beam_size=1,  # 지연 우선 (greedy)
            condition_on_previous_text=False,  # 짧은 조각마다 독립적으로
            without_timestamps=True,
            vad_filter=False,  # 무음 구간 나누기는 서버 Segmenter 가 한다
        )
        return " ".join(s.text.strip() for s in segments).strip()
