from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# 앱(Albino-client)이 응답을 기다리는 최대 시간 (network_timeout).
# 서버 쪽 제한값(OCR + 번역)은 이 안에 들어와야 결과가 앱에 닿는다 (#106)
APP_CLIENT_TIMEOUT_SECONDS = 12.0


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Albino Server"
    version: str = "0.1.0"
    api_prefix: str = "/api/v1"

    mock_mode: bool = True

    # mock | paddleocr
    ocr_engine: str = "paddleocr"
    ocr_det_model: str = "PP-OCRv6_small_det"
    ocr_rec_model: str = "PP-OCRv6_small_rec"
    # 한국어 인식 모델 (#139). 번역 언어가 한국어가 아닐 때(일본어) 이 모델로 읽는다.
    # 기본 모델은 한글을 못 읽고, 이 모델은 한글·영어는 읽지만 일본어는 못 읽는다.
    # 서버 시작 때 함께 로드한다 (메모리 더 씀). 비우면 끈다 (학교 서버처럼 메모리가 작을 때)
    ocr_korean_rec_model: str = "korean_PP-OCRv5_mobile_rec"
    # 긴 변을 이 값(px)으로 축소해서 인식한다. 0 이면 원본 크기. 좌표는 항상 원본 기준으로 반환.
    # 1280: 실제 스크린샷에서 게임 메뉴 글자 96% (640 은 45%), 프레임당 약 0.7초
    # (docs/ocr-poc.md, #7). 640 은 2배 이상 빠르지만 1080p 화면의 작은 UI 글자를 놓친다.
    # 자막·대화창만 보낼 때는 640 도 충분하다
    ocr_max_side: int = 1280
    # 축소 하한 배율. 0 이면 끔(긴 변을 항상 OCR_MAX_SIDE 로).
    # 0.375 면 1440p 는 960px, 4K 는 1440px 까지만 줄여서 14px 작은 UI 글자가 약 5px 로 남는다
    # (docs/ocr-poc.md "고해상도 캡처", #65)
    ocr_min_scale: float = 0.0
    # 뒤집힌(180도)·세로 글자 방향 판별 (OCR-08). 속도 차이는 거의 없다 (docs/ocr-poc.md)
    ocr_textline_orientation: bool = True
    # PaddleOCR 의 oneDNN(MKLDNN) CPU 가속. x86 CPU 에서 paddlepaddle 3.3.1 + PP-OCRv6 조합은
    # 추론이 NotImplementedError(ConvertPirAttribute2RuntimeAttribute)로 실패해서 기본은 끈다 (#71)
    ocr_enable_mkldnn: bool = False
    # 글자 인식 모델에 한 번에 넣는 줄 수. PaddleOCR 기본 6 보다 1 이 2배 이상 빠르고 정확도는 같다
    # (M3 Pro, 60줄 1080p 6.3초 → 2.6초, docs/ocr-poc.md "인식 배치 크기", #106)
    ocr_rec_batch_size: int = Field(default=1, ge=1)
    # 직전 프레임과 비교해 바뀐 영역만 다시 OCR 한다 (#111). 세션이 있을 때만, mock 은 제외.
    # 대사 몇 줄만 바뀐 60줄 화면: 전체 2.4초 → 0.2~0.5초 (docs/ocr-poc.md "바뀐 영역만 OCR")
    ocr_partial: bool = True
    # 바뀐 영역이 화면의 이 비율보다 넓으면 전체 OCR (영상·스크롤·장면 전환)
    ocr_partial_max_area: float = Field(default=0.4, gt=0, le=1)
    # 두 줄로 나뉜 자막·대화를 블록 하나로 합쳐 한 문장으로 번역한다 (#119).
    # 위아래로 붙고 크기·정렬이 맞고, 아랫줄이 소문자로 시작하거나 윗줄이 쉼표로 끝날 때만.
    # 합친 블록의 bbox 는 두 줄을 감싸는 상자 (앱이 그 안에서 줄바꿈해 그린다)
    ocr_merge_lines: bool = True
    # mock | deepl | openai
    translator_provider: str = "mock"
    deepl_api_key: str = ""
    openai_api_key: str = ""
    # OpenAI 번역 모델 (지연·비용 때문에 경량 모델 권장)
    openai_model: str = "gpt-5.4-mini"

    max_image_bytes: int = 5 * 1024 * 1024
    ocr_min_confidence: float = 0.5
    translation_cache_size: int = 5000
    # 마지막 요청 후 이 시간(초)이 지난 세션은 삭제 (NFR-07)
    session_ttl_seconds: int = 600
    # 자막 웹 주소(/overlay/{sessionId}): false 면 이 PC(localhost)에서만 열 수 있다 (#51).
    # 방송 프로그램이 다른 PC 에 있으면 true (같은 네트워크에서 주소를 알면 볼 수 있음)
    overlay_allow_remote: bool = False
    # 시청자용 낭독 페이지(/read/{token}) 한 세션에 동시에 연결할 수 있는 최대 수 (#52).
    # 넘으면 429 TOO_MANY_VIEWERS. 낭독 페이지는 토큰만 맞으면 다른 기기에서도 열린다
    read_max_viewers: int = 100

    # 앱 접속 토큰 (#91). 비어 있으면 검사하지 않는다 (로컬 시연·mock 연동).
    # 값이 있으면 OCR·번역·화면 번역·세션 요청과 WS 연결에 X-App-Token 헤더가
    # 같아야 한다 (401 UNAUTHORIZED). 학교 서버처럼 외부에서 접속할 수 있는 곳에서는 꼭 설정.
    # 로그·오류 메시지에 값을 남기지 않는다
    app_token: SecretStr = SecretStr("")

    # 클라이언트 IP 당 1분에 허용할 API 요청 수, 0 이면 제한 없음 (429 RATE_LIMITED)
    rate_limit_per_minute: int = 120
    # OCR 한 프레임 제한 시간 (504 TIMEOUT). OCR 은 한 번에 하나만 돌아서
    # 차례를 기다린 시간도 포함한다 (#106). 글자가 많은 화면은 줄 수에 비례해 느리다
    # (Mac 60줄 약 6초, docs/ocr-poc.md "글자 줄 수별").
    # 10초 = 앱 한도 12초 - 번역 몫 1.5초 - 전송 여유. 넘으면 결과가 앱에 닿지 못한다
    ocr_timeout_seconds: float = 10.0
    # 번역기 호출 1회 제한 시간. 일시 오류(503·504)는 base, base*2, ... 만큼 쉬고 재시도
    translation_timeout_seconds: float = 1.0
    translation_max_retries: int = 1
    translation_retry_base_seconds: float = 0.2
    # 요청 하나의 번역 전체 상한 (재시도·나눠 보내기·언어별 번역 포함, #64).
    # 3초 목표(NFR-01) = 전송 + OCR + 번역 1.5초 + 오버레이. 넘으면 남은 문장은 번역하지 않는다
    translation_deadline_seconds: float = 1.5
    # 번역기 연결 유지 주기(초), 0 이면 끔 (#121). DeepL 은 25~30초 쉬면 연결을 끊어
    # 다음 번역이 새 연결(약 1.1초)로 위 제한 시간을 넘긴다. 서버가 켜져 있는 동안 항상
    # 이 주기로 사용량 조회(글자 수 안 씀)를 보내 연결을 살려 둔다 (#123)
    translator_keepalive_seconds: float = 15.0
    # 요청 들어오는지 서버 로그로 보기 (#127). 이 주기(초)마다 어느 기기에서 몇 건 왔는지 요약하고,
    # 요청이 끊기거나 다시 오면 한 번씩 알린다. 아무도 안 쓰는 동안은 찍지 않는다. 0 이면 끔
    activity_log_seconds: float = 10.0

    # 범위 밖 선택 기능 (AGENTS.md "범위", #66). 기본은 꺼짐, 필요할 때만 켠다.
    # 음성 자막 WS /audio-stream (#15). false 면 음성 인식 엔진(Whisper)을 만들지 않는다
    enable_audio_stream: bool = False
    # 시청자용 낭독 페이지 /read/{token} (#52). false 면 낭독 주소 발급·페이지·이벤트가 404
    enable_read_page: bool = False

    # Prometheus 메트릭 /metrics (#79). false 면 404. 켜면 이 PC·사설 네트워크에서만 연다
    # (Docker 의 Prometheus 가 수집하도록). 숫자만 담고 이미지·문장은 넣지 않는다 (NFR-06)
    enable_metrics: bool = False

    # 음성 자막 (STT-02~04, P1). mock | whisper (faster-whisper, uv sync --group stt)
    stt_engine: str = "whisper"
    # Whisper 모델 크기: tiny | base | small | ... (영어 전용은 tiny.en, base.en)
    stt_model: str = "base.en"
    # 말이 끝났다고 보는 무음 길이, 한 문장 최대 길이, 인식 중 결과(partial) 주기
    stt_silence_ms: int = 600
    stt_max_segment_ms: int = 10000
    stt_partial_interval_ms: int = 1000

    # 원본 언어: DeepL 이 번역하는 원본 언어 (#131). 화면 번역에서 실제로 나오는 건
    # OCR 모델이 읽는 언어(영어·일본어·중국어·라틴 문자 언어)뿐이다
    supported_source_languages: tuple[str, ...] = (
        "en", "ja", "zh", "ko", "fr", "de", "es", "it", "pt", "nl", "pl", "sv", "da", "nb", "fi",
        "cs", "sk", "sl", "hu", "ro", "bg", "et", "lv", "lt", "tr", "id", "el", "ru", "uk",
        "ar",
    )  # fmt: skip
    # 번역 언어: 한국어, 일본어 (#137)
    supported_target_languages: tuple[str, ...] = ("ko", "ja")


@lru_cache
def get_settings() -> Settings:
    return Settings()
