# 번역 PoC (DeepL vs OpenAI)

이슈 #3 · 노션 백엔드 문서 2.4 (TRN-01, 02)

> **결정: DeepL (2026-12-24, #10).** DeepL 가벼운 측정(2026-12-23)과 실제 연동(번역 0.4~0.8초)을 보고 정했다. OpenAI 는 키가 없어 비교하지 않았다.
> 24문장으로 동작·속도·대략적인 품질만 확인했다. 표본이 작아 최종 선택 근거로는 부족하다 (아래 "결론").

## 목표

같은 테스트 문장으로 DeepL과 OpenAI를 비교해 **번역 서비스 1개를 근거와 함께 선택**한다.

## 비교 기준

| 기준 | 측정 방법 | 왜 중요한가 |
| --- | --- | --- |
| 속도 | 24문장 묶음 번역 1회 시간(중앙값), 한 문장 번역 시간 | 전체 지연 3초(NFR-01) 중 OCR이 약 0.6~0.8초를 쓴다 |
| 품질 | 사람이 번역 결과 표를 보고 판단 + chrF(참고 번역과 문자 겹침, 보조 지표) | 메뉴명은 짧고 정확하게, 대사는 자연스럽게, 고유명사는 일관되게 |
| 비용 | DeepL 과금 문자 수, OpenAI 입력·출력 토큰 → 공식 가격표 단가로 환산, 1,000문장당 비용 | 대사 한 줄마다 비용이 발생 (캐시로 줄임, TRN-05) |
| 묶음 번역 | 24문장을 한 요청으로 보내 순서·개수가 그대로 돌아오는지 | `/translations` 의 `items` 배열 (최대 50개) |

## 테스트 문장

`tests/data/translation_samples.json` — 24문장, 참고 번역 포함.

| 분류 | 개수 | 예시 |
| --- | --- | --- |
| menu | 5 | New Game, Upgrade Weapons, ITEM SHOP |
| ui | 4 | Not enough gold., Press E to interact |
| dialogue | 5 | Welcome, adventurer!, It's dangerous to travel alone. |
| proper_noun | 3 | Captain Eldoria awaits you at Ashfall Keep. |
| subtitle | 4 | Where were you last night? |
| idiom | 3 | That boss was a piece of cake. |

## 구현

- `app/services/translation/deepl_translator.py`: DeepL 공식 SDK, 리스트를 한 요청으로 번역
- `app/services/translation/openai_translator.py`: Chat Completions + JSON Schema 구조화 출력으로
  입력 배열과 같은 길이의 배열을 받는다. 개수가 다르면 오류(503)로 처리
- 모델은 `OPENAI_MODEL` (기본 `gpt-5.4-mini`, 경량 모델)
- API 서버 연결(`TRANSLATOR_PROVIDER`), 재시도·타임아웃 정책, `/health` 연동은 #4 에서 한다

## 실행

```bash
# .env 에 DEEPL_API_KEY, OPENAI_API_KEY (필요하면 OPENAI_MODEL) 설정 후
uv run python scripts/translation_benchmark.py \
  --deepl-usd-per-1m-chars <DeepL 단가> \
  --openai-usd-per-1m-input <입력 단가> --openai-usd-per-1m-output <출력 단가> \
  --out docs/translation-results.md
```

- 키가 하나만 있으면 그 서비스만 측정한다. 가격 옵션을 빼면 사용량만 기록한다.
- 1회 실행 비용: 24문장 × (묶음 3회 + 한 문장 5회) ≈ 1,000자 이내, 두 서비스 합쳐 몇 원 수준.

## 결과

전체 번역 결과 표: [`translation-results.md`](translation-results.md)

**환경:** Mac (Apple Silicon), 집 와이파이, DeepL API (공식 SDK), 2026-12-23.
`--providers deepl --runs 3 --single 5`. 사용량은 이번 측정 전체 약 2,500자 (벤치마크 약 1,850자 + 서버 확인 600자).

| 서비스 | 모델 | 묶음 번역 ms (24문장) | 한 문장 ms | chrF | 사용량 | 1,000문장당 비용 |
| --- | --- | --- | --- | --- | --- | --- |
| DeepL | - | 570 | 398 | 57.2 | 24문장 1회 600자 (문장당 약 25자) | 약 2.5만 자. Free 는 월 50만 자 안에서 무료, Pro 는 100만 자당 단가 × 0.025 |
| OpenAI | gpt-5.4-mini | TODO (키 없음) | TODO | TODO | TODO | TODO |

### 실제 서버로 확인 (`POST /api/v1/translations`, `mode=game`)

| 호출 | 왕복 ms | 서버 `translateMs` | 캐시 적중 | 순서·개수 |
| --- | --- | --- | --- | --- |
| 1회차 (24문장 묶음) | 536 | 519 | 0 / 24 | 그대로 (24개, id 순서 일치) |
| 2회차 (같은 요청) | 7 | 0 | 24 / 24 | 그대로 |

- 묶음 번역(TRN-02)이 실제 키로 동작한다. 같은 문장은 캐시(TRN-05)에서 나와 DeepL 을 부르지 않는다 (글자 0).

### 품질 메모 (24문장을 사람이 본 결과)

- **잘 된 것:** 메뉴·UI 대부분, 고유명사 음역(엘도리아, 바르카스, 스카이 레이더스), 관용구
  ("a piece of cake" → "식은 죽 먹기", "call it a day" → "오늘은 이만 끝내자"), 짧은 자막.
- **틀린 것:** "Welcome, adventurer!" → "모시겠습니다, 모험가님!" (오역).
  "Captain" → "선장" (문맥상 "대장"), "Continue" → "계속" (메뉴라면 "이어하기"), "Level 12 required" → "레벨 12 필수".
- **말투:** 대사를 대부분 존댓말("~습니다", "~하세요")로 옮긴다. 참고 번역의 반말 대사와 어긋난다.
  DeepL 은 한국어 말투(formality) 옵션이 없어 `mode` 설명을 context 로만 넘긴다.
- chrF 57.2 는 참고 번역 하나와의 글자 겹침이라, 말투 차이만으로도 낮아진다. 참고용이다.

## 결론

- **DeepL 은 속도 면에서 쓸 수 있다.** 24문장 묶음이 약 0.5~0.6초로, 번역 몫 상한(1.5초, `TRANSLATION_DEADLINE_SECONDS`) 안에 들어온다.
  캐시가 맞으면 0초라 반복되는 화면은 비용·지연이 거의 없다.
- **품질은 대체로 쓸 만하지만** 짧은 인사·메뉴 오역과 말투(존댓말 고정)가 보인다. 용어 사전(TRN-08)이나 문맥(TRN-04)으로 줄일 수 있는지 따로 본다.
- **DeepL 로 정했다 (2026-12-24, #10).** OpenAI 비교 없이 정했으므로, 품질 문제가 크면 아래 절차로 OpenAI 를 비교한다.

남은 일:

- [ ] OpenAI 키를 받으면 같은 스크립트로 비교 (`--providers openai`)
- [ ] 필요하면 큰 측정: 문장 약 150개, 묶음 크기별 지연 p90, 시연 흐름에서 시간당 글자 사용량
