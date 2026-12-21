#!/usr/bin/env bash
# Stop: 파이썬 코드가 바뀐 경우에만 lint + 테스트를 돌린다.
# 실패하면 exit 2 로 Claude 에게 결과를 돌려줘서 고치게 한다.
set -u
input=$(cat)
# 이미 Stop 훅 때문에 다시 돌고 있으면 무한 반복하지 않는다.
[[ "$(jq -r '.stop_hook_active // false' <<<"$input")" == "true" ]] && exit 0

cd "${CLAUDE_PROJECT_DIR:-.}" || exit 0
changed=$(git status --porcelain -- '*.py' pyproject.toml 2>/dev/null)
[[ -n "$changed" ]] || exit 0

if ! command -v uv >/dev/null 2>&1; then
  echo "uv 가 없어 검증을 건너뜀 (brew install uv)" >&2
  exit 0
fi

out=$(uv run --quiet ruff check . 2>&1 && uv run --quiet ruff format --check . 2>&1 && uv run --quiet pytest -q 2>&1)
if [[ $? -ne 0 ]]; then
  echo "검증 실패. 고친 뒤 끝내세요:" >&2
  tail -n 40 <<<"$out" >&2
  exit 2
fi
exit 0
