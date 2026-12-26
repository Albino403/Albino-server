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
| 방송 송출 중에도 3초 이내 | `latency_probe.py --interval 1` 송출 끔·켬 비교 → [`deploy.md`](deploy.md) 7장 (#86) | 백엔드 + Flutter |

## 리허설 화면 묶음 (시연 게임이 정해지기 전)

실제 게임 대신 공개 라이선스 스크린샷 13장(#7)을 앱 PC 화면에 띄워 놓고 캡처한다.
메뉴 3장, 기타 게임 화면 3장, 자막 4장, 대화창 3장이다.

1. 서버 Mac 에서 받는다. 이미지는 저장소에 올리지 않는다 (`.gitignore`).
   ```bash
   uv run python scripts/fetch_real_screenshots.py   # tests/images/real/ 에 13장
   ```
2. 폴더를 앱 PC 로 옮긴다 (USB·공유 드라이브). 공개 라이선스 자료라 팀 안에서 돌려 봐도 된다.
3. 앱 PC 에서 사진 앱으로 한 장씩 **전체 화면**으로 띄우고, 앱으로 캡처·번역한다.
   - 순서: `menu_*` → `other_*` → `dialog_*` → `subtitle_*`
   - 자막·대화창은 앱의 **영역 선택**으로 아래쪽 상자만 골라 한 번 더 본다 (전체 화면과 비교).
   - 같은 사진에 몇 초 머물러 서버 로그에 `ocr skipped` 가 찍히는지 본다.
4. 앱이 `mode` 를 보낸다면 `game` 으로 보낸다 (아래 "번역 품질").

## 리허설 순서 (제안)

1. 시연 PC 에서 `scripts/serve.py` 로 서버 실행 ([`deploy.md`](deploy.md)), `demo_check.py` 통과 확인
   - `.env` 에 예전 값(`OCR_MAX_SIDE=640`, `OCR_TIMEOUT_SECONDS=5`)이 남아 있으면 고친다. 서버 시작 로그의
     `PaddleOCR loaded (... max_side=1280 ...)` 로 확인한다
2. 앱 PC 에서 `/health` 접속 확인 (같은 네트워크)
3. 게임 메뉴 → 간판 → 대화창 → 영상 자막 순서로 실제 화면 번역, 지연·오인식 기록 (위 "리허설 화면 묶음")
4. 같은 화면에 머물러 서버 로그에서 `ocr skipped` 확인
5. 네트워크를 끊거나 번역 키를 비워 오류 표시 확인 (앱이 원문을 유지하는지)
6. 발견한 문제는 이슈로 남긴다

## 기록

| 날짜 | 환경 | 결과 | 메모 |
| --- | --- | --- | --- |
| 2026-12-21 | 개발 Mac (M3 Pro), PaddleOCR CPU, 번역 mock, 로컬 | 8/8 (번역은 mock 이라 ⚠️) | 문장 36/36, 위치 36/36, OCR+번역 중앙값 820ms, 같은 화면 2번째 OCR 0ms |
| 2026-12-22 | 같은 Mac, PaddleOCR CPU `OCR_MAX_SIDE=640`, 번역 mock, 로컬 | 8/8 (번역은 mock 이라 ⚠️) | 문장 35/36, 위치 33/36, OCR+번역 중앙값 479ms (최대 496ms), 같은 화면 2번째 OCR 0ms. 오류 처리·이미지 미저장·번역 상한 테스트 36개 통과 |
| 2026-12-26 | 같은 Mac, `OCR_MAX_SIDE=1280`·배치 1·바뀐 영역만 OCR, **DeepL 실제 번역**, 로컬 | **8/8** | 문장 36/36, 위치 36/36 (1280 이라 640 의 차이가 사라짐), OCR+번역 중앙값 588ms (최대 1046ms), 같은 화면 2번째 OCR 0ms·번역 캐시. 실제 스크린샷 13장 번역은 아래 |
| 2026-12-26 저녁 | 같은 Mac, 랜 주소(`http://<IP>:8000`)로 접속, DeepL | 7/8 → **8/8** | 서버를 켜고 10분쯤 뒤 첫 실행은 "한국어 번역" 실패 (대화 3문장 번역 없음). DeepL 이 25~30초 쉬면 연결을 끊어 새 연결(약 1.1초)이 번역 제한 1초를 넘긴 것. 바로 다시 돌리면 8/8, 중앙값 569ms. #121 에서 연결 유지로 고침 |
| 2026-12-26 밤 | 같은 Mac, DeepL. #122 (최근 5분만 연결 유지) → #123 (항상 유지) | 7/8 → **8/8** | #122 로 켠 서버를 6분 반 쉬었더니 다시 7/8 (5분 활동 창이 끝나 연결이 끊김). #123 서버는 시작 후 6분 반 아무 요청 없이 둔 뒤 첫 실행부터 8/8, 중앙값 610ms |

2026-12-22 정확도 차이는 640px 축소에서만 나온다 (축소 없이는 36/36 · 36/36):

- `dialog_3.png` "The bridge to the north has collapsed." → 끝의 마침표를 놓침
- `menu_2.png` "Map", `sign_3.png` "Potions" → 상자가 실제보다 위아래로 커서 IoU 0.48 · 0.49 (기준 0.5)

오버레이가 원문을 가리는 데는 문제없는 수준이지만, 작은 글자·고해상도 캡처에서는 더 커질 수 있다 → #65 에서 확인.

## 번역 품질 (2026-12-26, 실제 스크린샷 13장, DeepL)

`scripts/translation_review.py` 로 #7 의 실제 스크린샷 13장을 서버(1280, DeepL, `mode=general`)에 보냈다.
문장 151개, 원문 2150자. 단계별 시간(서버 안): OCR 중앙값 689ms (최대 2065ms), 번역 441ms (최대 559ms),
합계 1169ms (최대 2631ms).

```bash
uv run python scripts/translation_review.py --url http://localhost:8000   # 실제 번역기면 비용이 든다
```

- **대화창·자막·안내문은 자연스럽다.** "The bridge collapsed last night." → "어젯밤에 다리가 무너졌습니다.",
  "Notice: game will end at the end of this turn due to 'endturn' server setting." →
  "공지: 'endturn' 서버 설정에 따라 이번 턴이 끝나면 게임이 종료됩니다."
- **짧은 UI 단어는 뜻을 잘못 고르는 경우가 있다.** `mode=game` 으로 보내면 절반 이상 나아진다.

| 원문 | `general` (지금 기본) | `game` |
| --- | --- | --- |
| OK | 알겠습니다 | **확인** |
| Recruiting | 채용 | **모집 중** |
| Waiting: | 기다림: | **대기 중:** |
| Turns: 29 | 회전 수: 29 | **턴: 29** |
| Orders | 주문 | **명령** |
| Game View Orders Report Colopedia (메뉴 줄이 한 줄로 묶임) | 게임 보기 주문 보고서 콜로피디아 | **게임 보기, 명령, 보고서, 콜로피디아** |
| Turn Done | '완료'로 전환 | '완료'로 전환 (틀림, "턴 종료") |
| Transfer Credits: £0 | 이수 학점: £0 | 이수 학점: £0 (틀림, 게임에서는 "환승 수익") |
| Report | 보고서 | 신고 (나빠짐) |

- **두 줄 자막은 줄마다 따로 번역된다.** "I've been searching for him" / "for a very long time." →
  "나는 그를 찾아 헤매고 있다" / "아주 오랫동안." 뜻은 통하지만 한 문장으로 번역하는 것보다 어색하다.
- **OCR 오인식이 번역까지 간다.** "eeds Woods"(Leeds 의 L 을 놓침) → "이즈 우즈", "血Government" → "혈정부".
  "Capacity: 200passenqers" → "수용 인원: 200명" 처럼 DeepL 이 고쳐 주는 경우도 있다.
- **숫자·기호만인 줄도 번역기로 간다.** 151줄 중 34줄(132자, 원문의 6%)이 "34", "£972,336–" 같은 게임 수치다.
  비용이 조금 들고, "€486.168" → "486.168 유로" 처럼 화면 표기가 바뀐다.

<!-- TODO(#9): Flutter 연결 리허설 결과를 추가한다 (친구 PC, 리허설 화면 묶음) -->
