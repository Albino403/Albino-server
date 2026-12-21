@AGENTS.md

## Claude Code 전용

- `.claude/settings.json` 의 hooks 가 자동으로 동작한다 (`uv sync` 로 `.venv` 가 있어야 함).
  - 파이썬 파일 수정 직후: ruff format + 자동 수정. 남은 린트 오류는 바로 알려준다.
  - 작업을 끝내려 할 때: 코드가 바뀌었으면 `scripts/check.py` 실행. 실패하면 끝낼 수 없다.
  - main 직접 커밋·푸시, force push, PR 머지, `.env` 수정은 차단된다.
- 이슈 작업은 `/work-issue <번호>` 로 시작한다 (`.claude/skills/work-issue`).
- 엔진·엔드포인트 작업 때는 `add-engine`, `add-endpoint` 스킬이 자동으로 쓰인다.
- 개인 설정은 `.claude/settings.local.json` 에 둔다 (커밋 안 됨).
