# OCR PoC 결과 (PaddleOCR)

측정일 2026-12-21 · PaddleOCR 3.8.0 / paddlepaddle 3.3.1 · Apple Silicon Mac, **CPU only**

## 결론

- 기본값: **PP-OCRv6_small (det + rec), 원본 크기 인식**
  - 1280×720 프레임당 중앙값 **637ms** (최대 804ms), 테스트 문장 36/36 완전 일치
  - 노션 0.3 기준(프레임당 1초 이하)을 축소 없이 만족
- 기본 모델(PP-OCRv6_medium)은 정확도는 같지만 2.4초 → 서버 기본값으로 부적합
- 더 빨라야 하면: `OCR_MAX_SIDE=640` (1/2 축소, 287ms) 또는 영역 캡처(CAP-04)

## 측정 결과

테스트 이미지 12장(게임 메뉴·간판·NPC 대화창·영상 자막 각 3장, 1280×720), 이미지마다 3회 실행 후 중앙값.
`region`은 대화창·자막 영역만 잘라서 보낸 경우(6장).

| 모델 | 입력 | 프레임당 ms (중앙값) | 최대 ms | 문장 완전 일치 | 문자 정확도 % | bbox IoU | 오검출 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| v6_medium | full | 2372 | 2772 | 36/36 | 100.0 | 0.74 | 0 |
| v6_medium | half | 896 | 1357 | 36/36 | 100.0 | 0.66 | 0 |
| v6_medium | region | 1057 | 1485 | 13/13 | 100.0 | 0.84 | 0 |
| **v6_small** | **full** | **637** | **804** | **36/36** | **100.0** | **0.71** | **0** |
| v6_small | half | 287 | 540 | 35/36 | 99.9 | 0.69 | 0 |
| v6_small | region | 349 | 480 | 13/13 | 100.0 | 0.81 | 0 |
| v6_tiny | full | 294 | 339 | 35/36 | 99.9 | 0.70 | 0 |
| v6_tiny | half | 108 | 158 | 34/36 | 99.5 | 0.65 | 0 |
| v6_tiny | region | 134 | 181 | 11/13 | 99.4 | 0.80 | 0 |
| v5_mobile | full | 693 | 1427 | 34/36 | 99.2 | 0.76 | 1 |
| v5_mobile | half | 404 | 776 | 35/36 | 99.7 | 0.70 | 0 |
| v5_mobile | region | 582 | 741 | 10/13 | 95.5 | 0.80 | 1 |

- 서버 첫 실행 때 모델을 내려받는다(`~/.paddlex/official_models`, 수십 MB). 이후 로드는 1초 이내.
- 실제 API 왕복(`POST /api/v1/ocr`, v6_small): decode 6~12ms + OCR 약 780ms.

## 좌표

- bbox는 원본 프레임 기준 픽셀, 원점 왼쪽 위. 축소해서 인식해도 원래 크기로 되돌려서 반환한다.
- IoU가 0.7 안팎인 이유: PaddleOCR 상자가 글자 위아래에 3~9px 여백을 둔다(정답은 글자에 딱 맞는 상자).
  위치 자체는 정확하며, 오버레이로 원문을 덮는 용도로는 이 여백이 오히려 적당하다.
- 같은 줄의 인접 단어 상자는 문장 하나로 합친다(OCR-03, `app/services/ocr/grouping.py`).

## 실제 스크린샷 재측정 (#7)

합성 이미지는 실제 화면보다 쉽다. 실제 게임·영상 스크린샷과 팀원 Windows PC 로 다시 잰다.
이미지는 저작권 때문에 저장소에 올리지 않고 정답 라벨(`tests/images/real/labels.json`)만 커밋한다.
모으는 법과 라벨 형식은 [`tests/images/real/README.md`](../tests/images/real/README.md).

### 측정 절차 (팀원 PC 포함)

1. 공유받은 스크린샷을 `tests/images/real/` 에 넣는다 (`labels.json` 에 적힌 파일 이름 그대로).
2. 실행:
   ```bash
   uv sync --group ocr
   uv run --group ocr python scripts/ocr_real_benchmark.py --dump > ocr-real-<이름>.txt
   ```
3. 출력 첫 줄(환경)과 표를 아래에 붙인다. 오인식 사례는 `--dump` 출력에서 골라 적는다.
4. 프레임당 중앙값이 **1초를 넘으면** 줄이는 순서 (노션 0.3):
   `OCR_MAX_SIDE=640` (표의 half) → 영역 캡처 (표의 region) → GPU.
5. 신뢰도 기준값 표에서 "잃은 문장" 없이 "오검출"이 가장 적은 값을 `OCR_MIN_CONFIDENCE` 후보로 고른다.

### 결과

<!-- TODO(#7): 측정 후 표를 채운다. scripts/ocr_real_benchmark.py 출력 그대로 붙이면 된다. -->

| PC | 환경 (스크립트 첫 줄) | 입력 | 프레임당 ms (중앙값) | 최대 ms | 문장 완전 일치 | 문자 정확도 % | 놓침 | 오검출 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Mac (개발) | 측정 전 | full | | | | | | |
| Windows (팀원) | 측정 전 | full | | | | | | |

오인식 사례:

| 화면 종류 | 정답 | 인식 결과 | 신뢰도 | 원인 추정 |
| --- | --- | --- | --- | --- |
| | | | | |

신뢰도 기준값: 측정 전 (현재 `OCR_MIN_CONFIDENCE=0.5`)

## 한계 / 다음 할 일

- 실제 스크린샷·Windows PC 재측정은 위 "실제 스크린샷 재측정" 절차로 진행 중 (#7).
- 기울어진 글자(OCR-08, P2)는 `use_textline_orientation=False`로 꺼 둔 상태.

## 재현

```bash
uv sync --group ocr
uv run python scripts/make_test_images.py          # 테스트 이미지 + 정답 생성
uv run --group ocr python scripts/ocr_benchmark.py # 전체 비교 (약 6분)
uv run --group ocr python scripts/ocr_benchmark.py --models v6_small --sizes full --verbose
uv run --group ocr python scripts/ocr_real_benchmark.py --dump  # 실제 스크린샷 (tests/images/real/)
```
