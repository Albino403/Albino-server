# 통합 테스트·시연 리허설 (#9)

노션 백엔드 문서 7장 "최종 시연 검증" 체크리스트. 서버만으로 확인할 수 있는 항목은
`scripts/demo_check.py` 가 자동으로 돌고, 나머지는 리허설 때 사람이 확인한다.

## 시연 전 점검

```bash
# 시연에 쓸 설정(.env)으로 서버를 띄운 뒤
uv run python scripts/demo_check.py --url http://<서버 주소>:8000
```

실패(❌)가 있으면 종료 코드 1. mock 엔진이면 ⚠️ 로 표시된다 (시연은 실제 엔진으로).

## 체크리스트

| 노션 7장 항목 | 확인 방법 | 담당 |
| --- | --- | --- |
| 서버 실행 후 /health 정상 응답 | `demo_check.py` 자동 | 백엔드 |
| 테스트 이미지의 영어와 좌표가 정확히 반환 | 자동 (합성 이미지 12장, 문장 일치 95%·위치 90% 이상) · 실제 스크린샷은 #7 | 백엔드 |
| 영어가 자연스러운 한국어로 번역 | 자동은 "한글이 나오는지"까지. 품질은 사람이 보고 판단 (#3 비교표) | 백엔드 |
| 같은 화면 반복 시 OCR·번역 호출 감소 | 자동 (2번째 요청 skipped, OCR 0ms, 번역 캐시) + 서버 로그 `ocr skipped`, `cache hits` | 백엔드 |
| 저신뢰 OCR 결과는 번역하지 않음 | 자동 (`minConfidence` 미만 블록 없음) · 테스트 `test_errors.py` | 백엔드 |
| 번역 API 장애·타임아웃 시 정해진 오류 | 테스트 `test_errors.py`, `test_translation_retry.py` (실제 장애는 만들지 않음) | 백엔드 |
| 이미지가 서버에 저장되지 않음 | 자동 테스트 `test_no_storage.py` + 점검 기록 [`privacy.md`](privacy.md) | 백엔드 |
| API 키가 저장소와 앱에 없음 | 저장소: 자동 (키 모양 검색) · 앱: Flutter 팀 확인 | 백엔드 + Flutter |
| Flutter 연결 상태 실제 지연·OCR 실패 기록 | `latency_probe.py` + 앱 측정 → [`flutter-integration.md`](flutter-integration.md) | 백엔드 + Flutter |
| 시연 서버 환경 준비 ([`deploy.md`](deploy.md)) | #36 | 백엔드 |

## 리허설 순서 (제안)

1. 시연 PC 에서 `scripts/serve.py` 로 서버 실행 ([`deploy.md`](deploy.md)), `demo_check.py` 통과 확인
2. 앱 PC 에서 `/health` 접속 확인 (같은 네트워크)
3. 게임 메뉴 → 간판 → 대화창 → 영상 자막 순서로 실제 화면 번역, 지연·오인식 기록
4. 같은 화면에 머물러 서버 로그에서 `ocr skipped` 확인
5. 네트워크를 끊거나 번역 키를 비워 오류 표시 확인 (앱이 원문을 유지하는지)
6. 발견한 문제는 이슈로 남긴다

## 기록

| 날짜 | 환경 | 결과 | 메모 |
| --- | --- | --- | --- |
| 2026-12-21 | 개발 Mac (M3 Pro), PaddleOCR CPU, 번역 mock, 로컬 | 8/8 (번역은 mock 이라 ⚠️) | 문장 36/36, 위치 36/36, OCR+번역 중앙값 820ms, 같은 화면 2번째 OCR 0ms |

<!-- TODO(#9): 실제 번역기·Flutter 연결 리허설 결과를 추가한다 -->
