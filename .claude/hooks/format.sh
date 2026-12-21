#!/usr/bin/env bash
# PostToolUse: Edit/Write 로 바뀐 .py 파일을 ruff 로 정리한다.
set -u
file=$(jq -r '.tool_input.file_path // empty')
[[ "$file" == *.py ]] || exit 0
[[ -f "$file" ]] || exit 0
command -v uv >/dev/null 2>&1 || exit 0

cd "${CLAUDE_PROJECT_DIR:-.}" || exit 0
uv run --quiet ruff check --fix --quiet "$file" >/dev/null 2>&1
uv run --quiet ruff format --quiet "$file" >/dev/null 2>&1
exit 0
