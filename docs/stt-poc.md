# 음성 인식 PoC 결과 (Whisper 로컬, faster-whisper)

측정일 2026-12-21 · faster-whisper 1.2.1 / ctranslate2 4.9.4 · Apple M3 Pro, macOS 26.5.1, **CPU int8**

## 결론

- 기본값: **`STT_MODEL=base.en`**
  - 문장 하나(1.5~3.4초 분량) 인식 중앙값 **247ms** (최대 302ms), 단어 오류율(WER) 2.6%
  - 말이 끝난 뒤 자막(final)까지 실측 **약 0.85초** (무음 판정 600ms + 인식, 번역은 mock).
    실제 번역기를 쓰면 번역 시간(보통 0.3~1초)이 더해진다
- `tiny.en` 은 117ms 로 더 빠르고 이번 문장에서는 정확도도 비슷했다. 실제 게임 음성(배경음 섞임)으로 다시 비교할 것
- `small.en` 은 894ms 로 느린데 이 문장들에서는 더 정확하지도 않았다 → 서버 기본값으로 부적합
- API 비용 없음. 모델은 첫 실행 때 내려받는다 (tiny 75MB, base 145MB, small 480MB 정도)

## 측정 결과

macOS `say` 로 읽힌 게임·영상 대사 8문장 × 음성 2개(Samantha en_US, Daniel en_GB),
16kHz mono 16-bit. 문장마다 3회 실행. RTF 는 처리 시간 / 소리 길이.

| 모델 | 로드 | 문장당 ms (중앙값) | 최대 ms | RTF 중앙값 | 평균 WER |
| --- | --- | --- | --- | --- | --- |
| tiny.en | 0.6s | 117 | 169 | 0.05 | 0.013 |
| **base.en** | **0.4s** | **247** | **302** | **0.10** | **0.026** |
| small.en | 0.6s | 894 | 1011 | 0.37 | 0.047 |

- 로드 시간은 모델이 캐시된 뒤 기준. 처음 내려받을 때는 수 초~수십 초 걸린다.
- WER 오류는 대부분 표기 차이다: "three" → "3", "space bar" → "spacebar", "Quest" → "request".
- 시스템 기본 음성이 한국어면 `say` 가 영어를 한국어 억양으로 읽어 WER 이 0.4~0.9 로 나빠졌다.
  스크립트는 영어 음성을 고정한다 (`--voice`).

## 실시간 경로 확인 (WS /audio-stream)

서버를 `MOCK_MODE=false STT_ENGINE=whisper TRANSLATOR_PROVIDER=mock` 으로 띄우고, 두 문장(사이 1초 무음)을
200ms 조각으로 실제 속도에 맞춰 보냈다.

| 문장 | 말 구간 | final 도착 | 말 끝 → final |
| --- | --- | --- | --- |
| The dragon is sleeping in the northern cave. | 0~2010ms | 2892ms | 882ms |
| Quest complete, return to the village elder for your reward. | 3240~6480ms | 7332ms | 852ms |

partial 은 말하는 동안 약 1초마다 왔다 ("Quest complete." → "… return to the villain" → …).

처음에는 Segmenter 가 말 구간만 잘라 넘겨서 첫·끝 단어를 놓쳤다
("dragon is sleeping in the northern Cape."). 소리가 작은 말 끝(cave 의 v)이 문턱 아래로 잘리고,
말 바로 앞에 여백이 없으면 Whisper 가 첫 단어를 빠뜨렸다. 인식기에 앞 150ms(모자라면 무음으로 채움)와
뒤 300ms 를 붙여 넘기도록 고친 뒤 두 문장 모두 정확히 나왔다.

## 켜기 (기본 꺼짐)

음성 자막은 이번 범위 밖 선택 기능이라 기본으로 꺼져 있다 (#66). 꺼져 있으면 서버가 Whisper 를 읽지 않고,
`/audio-stream` 은 `NOT_FOUND` 오류를 보내고 1008 로 닫으며, `/health` 의 `stt.engine` 은 `disabled` 다.
쓰려면 `uv sync --group stt` 후 `.env` 에 `ENABLE_AUDIO_STREAM=true`.

## 측정 방법

```bash
uv sync --group stt
uv run python scripts/stt_benchmark.py --model tiny.en --model base.en --model small.en
```

- 인식 설정: `beam_size=1`, `condition_on_previous_text=False`, `without_timestamps=True`,
  `vad_filter=False` (구간 나누기는 서버 Segmenter 가 한다).
- 합성 음성은 임시 폴더에서 만들고 바로 지운다.

## 한계와 남은 일

- 합성 음성은 깨끗한 단일 화자다. 실제 게임·영상 오디오는 배경 음악·효과음이 섞여 있어 정확도가 떨어진다.
- Segmenter 는 소리 크기(RMS)로 말과 무음을 가른다. 배경음이 계속 깔리면 문장이 안 끊기고
  `STT_MAX_SEGMENT_MS`(10초)마다 잘린다. TODO(STT-02): 실제 오디오로 확인하고 필요하면 Silero VAD 같은
  음성 판별로 바꾼다.
- partial 은 지금까지의 소리 전체를 매번 다시 인식한다 (1초마다). 긴 문장일수록 partial 비용이 커지지만
  final 은 항상 우선 처리하고 밀린 partial 은 버린다.
- Windows(독립 앱 방향)에서는 측정하지 않았다. ctranslate2 의 MPS·CUDA 백엔드도 아직 시험하지 않았다.
