# 번역 PoC (DeepL vs OpenAI)

이슈 #3 · 노션 백엔드 문서 2.4 (TRN-01, 02)

> **상태: 측정 대기.** 어댑터, 테스트 문장, 비교 스크립트는 준비되었다.
> DeepL·OpenAI API 키를 `.env` 에 넣고 아래 "실행" 을 돌리면 결과표가 나온다.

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

_측정 후 `docs/translation-results.md` 의 요약표를 여기에 옮기고, 아래 결론을 채운다._

| 서비스 | 모델 | 묶음 번역 ms | 한 문장 ms | chrF | 1,000문장당 비용 |
| --- | --- | --- | --- | --- | --- |
| DeepL | - | | | | |
| OpenAI | gpt-5.4-mini | | | | |

## 결론

_(측정 후 작성: 선택한 서비스, 근거, 남은 위험)_
