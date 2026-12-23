# 번역 PoC 측정 결과 (DeepL, 2026-12-23)

`scripts/translation_benchmark.py --providers deepl --runs 3 --single 5` 출력. 정리와 결론은 [`translation-poc.md`](translation-poc.md).

## 요약

테스트 문장 24개, 묶음 번역 3회 중앙값, 한 문장 번역 5개 중앙값.

| 서비스 | 모델 | 묶음 번역 ms | 한 문장 ms | chrF | 사용량 (1회) | 비용 (1회) | 1,000문장당 비용 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| deepl | - | 570 | 398 | 57.2 | billed_characters=600 | 가격 입력 필요 | - |

chrF 는 참고 번역과의 문자 겹침 정도라 **대략적인 참고용**이다.
품질은 아래 표를 사람이 보고 판단한다.

## 번역 결과

| 분류 | 원문 | 참고 번역 | deepl |
| --- | --- | --- | --- |
| menu | New Game | 새 게임 | 새 게임 |
| menu | Continue | 이어하기 | 계속 |
| menu | Save Game | 게임 저장 | 게임 저장 |
| menu | Upgrade Weapons | 무기 강화 | 무기 업그레이드 |
| menu | ITEM SHOP | 아이템 상점 | 아이템 상점 |
| ui | Quest Completed! | 퀘스트 완료! | 퀘스트 완료! |
| ui | Not enough gold. | 골드가 부족합니다. | 골드가 부족합니다. |
| ui | Press E to interact | E를 눌러 상호작용 | E 키를 눌러 상호작용하세요 |
| ui | Level 12 required | 레벨 12 필요 | 레벨 12 필수 |
| dialogue | Welcome, adventurer! | 환영합니다, 모험가님! | 모시겠습니다, 모험가님! |
| dialogue | Would you like to buy something? | 뭔가 사시겠어요? | 무언가 구매하시겠습니까? |
| dialogue | It's dangerous to travel alone. | 혼자 다니는 건 위험해요. | 혼자 여행하는 것은 위험합니다. |
| dialogue | The bridge to the north has collapsed. | 북쪽 다리가 무너졌어. | 북쪽의 다리가 무너졌습니다. |
| dialogue | Find another way through the forest. | 숲을 지나는 다른 길을 찾아. | 숲을 통과할 다른 길을 찾아보세요. |
| proper_noun | Captain Eldoria awaits you at Ashfall Keep. | 엘도리아 대장이 애시폴 요새에서 기다리고 있습니다. | 엘도리아 선장이 애쉬폴 요새에서 여러분을 기다리고 있습니다. |
| proper_noun | Return the Moonstone Amulet to Elder Varkas. | 문스톤 부적을 장로 바르카스에게 돌려주세요. | 문스톤 부적을 바르카스 장로에게 돌려주십시오. |
| proper_noun | The Sky Raiders have taken over Port Halden. | 스카이 레이더스가 할든 항구를 점령했다. | 스카이 레이더스가 포트 할덴을 점령했습니다. |
| subtitle | I never thought we'd make it this far. | 여기까지 올 줄은 몰랐어. | 우리가 여기까지 올 줄은 꿈에도 생각 못 했어. |
| subtitle | Where were you last night? | 어젯밤에 어디 있었어? | 어젯밤에 어디 있었어? |
| subtitle | I was at home, I swear. | 집에 있었어, 맹세해. | 정말이지, 난 집에 있었어. |
| subtitle | Get down! They're coming! | 엎드려! 놈들이 온다! | 엎드려! 놈들이 온다! |
| idiom | Hang in there, we're almost done. | 조금만 버텨, 거의 다 됐어. | 조금만 더 힘내세요, 이제 거의 다 끝났어요. |
| idiom | That boss was a piece of cake. | 그 보스는 식은 죽 먹기였어. | 그 보스는 식은 죽 먹기였어. |
| idiom | Let's call it a day. | 오늘은 여기까지 하자. | 오늘은 이만 끝내자. |
