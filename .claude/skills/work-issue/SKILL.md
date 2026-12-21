---
name: work-issue
description: GitHub 이슈 하나를 브랜치 생성부터 구현, 검증, PR 생성까지 진행한다. 사용법 /work-issue <이슈번호>
argument-hint: <이슈번호>
disable-model-invocation: true
---

# 이슈 작업: #$ARGUMENTS

AGENTS.md 의 규칙과 작업 흐름을 따른다. 단계마다 짧게 진행 상황을 알린다.

## 1. 이슈 파악

```bash
gh issue view $ARGUMENTS --json number,title,body,labels,assignees,state
```

- 이슈가 없거나 닫혀 있으면 멈추고 알린다.
- 체크리스트, 완료 기준, 노션 기능 ID(OCR-xx, TRN-xx…)를 정리한다.
- 관련 코드를 읽는다. 본문에 연결된 이슈(#번호)가 있으면 그것도 확인한다.
- **팀 합의가 필요한 결정**(API 필드 변경, 외부 서비스 선택, 비용 발생, 범위가 애매함)이 있으면
  구현 전에 사용자에게 묻는다. 그 외에는 합리적인 기본값으로 진행하고 PR 본문에 적는다.
- 외부 API 키가 필요한데 없으면 인터페이스 + 가짜 구현 + 테스트까지만 하고 PR 에 적는다.

## 2. 브랜치

```bash
git status --short
```

커밋 안 된 변경이 있으면 멈추고 사용자에게 알린다. 없으면:

```bash
git switch main
git pull
git switch -c feat/$ARGUMENTS-<짧은-영문-설명>
```

## 3. 구현

- 이슈 체크리스트 순서대로 진행한다. 범위 밖 작업은 하지 않는다.
- 새 동작마다 테스트를 추가한다 (정상 + 오류 케이스). 외부 API 는 가짜로 대체한다.
- API 응답 형식이 노션 API 명세서와 달라지면 반드시 PR 에 적는다.
- 설정을 추가하면 `core/config.py` 와 `.env.example` 를 같이 고친다. README 의 표·구조도 맞춘다.
- **작업 단위가 하나 끝날 때마다 바로 커밋한다** (AGENTS.md "커밋 규칙"). 마지막에 한 번에 몰아서 커밋하지 않는다.
  보통 순서: 의존성·설정 → 핵심 구현(모듈별) → 테스트 → 연결(라우터·팩토리) → 문서.

```bash
git add <이번 단위의 파일들>
git commit -m "<타입>: <무엇을 했는지> (#$ARGUMENTS)"
```

## 4. 검증

```bash
uv run python scripts/check.py
```

실패하면 고치고 다시 실행한다. 서버 동작이 바뀌었으면 uvicorn 을 띄워 실제 요청으로 한 번 확인하고
서버를 종료한다.

## 5. 커밋·PR

검증 중에 고친 것도 별도 커밋으로 남긴다 (`fix: ...`, `test: ...`). 커밋 목록을 확인한다:

```bash
git log --oneline main..HEAD   # 작업 단위별로 여러 개여야 한다. 하나뿐이면 나눌 수 있는지 다시 본다
git push -u origin HEAD
gh pr create --base main --title "<이슈 제목>" --label <이슈 라벨> --body "<본문>"
```

PR 본문 형식:

```markdown
Closes #<번호>

## 요약
<무엇을 왜, 1~3줄>

## 변경 사항
- <파일/모듈>: <변경>

## 확인 방법
<명령어, 요청 예시>

## 남은 일 / 리뷰 포인트
- <이슈 체크리스트 중 못 한 것, 범위 밖에서 발견한 문제, 팀 합의 필요 사항>
```

CI 확인:

```bash
gh pr checks <PR번호> --watch
```

실패하면 `gh run view <run-id> --log-failed` 로 원인을 보고 고쳐서 다시 push 한다.

## 6. 보고

PR 링크, CI 결과, 이슈 체크리스트 중 완료/미완료 항목, 사용자가 결정해야 할 것을 짧게 알린다.
PR 머지는 하지 않는다. (사람이 머지할 때는 merge commit 으로 커밋을 보존한다)
