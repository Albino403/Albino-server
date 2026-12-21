"""PreToolUse: 위험한 작업 차단.

exit 2 + stderr 이면 도구 실행이 막히고 이유가 에이전트에게 전달된다.

- main 브랜치에서 직접 commit / push
- main 으로 push, force push, --no-verify
- .env 파일 수정 (API 키 보호, .env.example 은 허용)
"""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

PROTECTED = {"main"}


def block(reason: str) -> None:
    print(f"[guard] 차단: {reason}", file=sys.stderr)
    sys.exit(2)


def current_branch(cwd: str | None = None) -> str:
    """cwd 저장소의 현재 브랜치. 저장소가 아니거나 실패하면 빈 문자열."""
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=cwd or None,
            capture_output=True,
            text=True,
            timeout=5,
        )
        return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


SEGMENT_SPLIT = re.compile(r"&&|\|\||[;|\n]")
GIT_CMD = re.compile(r"^(?:\w+=\S*\s+)*git\s+(?:-C\s+(\S+)\s+)?(commit|push)\b(.*)$")
CD_CMD = re.compile(r"^cd\s+(\S+)\s*$")


def resolve_dir(base: str, path: str) -> str:
    path = os.path.expanduser(path.strip("'\""))
    return os.path.normpath(os.path.join(base, path))


def is_protected_ref(ref: str, branch: str) -> bool:
    target = ref.split(":")[-1].removeprefix("refs/heads/")
    return target in PROTECTED or (target == "HEAD" and branch in PROTECTED)


def check_push(args: list[str], branch: str) -> None:
    if any(a in {"--force", "-f", "--force-with-lease"} or a.startswith("+") for a in args):
        block("force push 는 사람이 직접 하세요.")
    positional = [a for a in args if not a.startswith("-")]
    refspecs = positional[1:]  # 첫 번째는 remote
    if (not refspecs and branch in PROTECTED) or any(is_protected_ref(r, branch) for r in refspecs):
        block("main 으로 push 하지 마세요. 기능 브랜치를 push 하고 PR 을 올리세요.")


def check_bash(command: str, cwd: str | None = None) -> None:
    """명령을 &&, ;, |, 줄바꿈 단위로 나눠 각 git 명령의 인자만 검사한다.

    브랜치는 그 git 명령이 실제로 실행되는 폴더 기준이다 (`cd`, `git -C` 반영).
    """
    cwd = cwd or os.getcwd()
    for segment in SEGMENT_SPLIT.split(command):
        segment = segment.strip()
        if re.match(r"^gh\s+pr\s+merge\b", segment):
            block("PR 머지는 팀원 리뷰 후 사람이 하세요.")
        if cd := CD_CMD.match(segment):
            cwd = resolve_dir(cwd, cd.group(1))
            continue
        match = GIT_CMD.match(segment)
        if not match:
            continue
        git_dir = resolve_dir(cwd, match.group(1)) if match.group(1) else cwd
        branch = current_branch(git_dir)
        sub, args = match.group(2), match.group(3).split()
        if "--no-verify" in args or (sub == "commit" and "-n" in args):
            block("--no-verify 로 검사를 건너뛸 수 없습니다.")
        if sub == "commit" and branch in PROTECTED:
            block(
                f"{branch} 에 직접 커밋하지 마세요. 기능 브랜치(feat/<번호>-<작업>)에서 커밋하세요."
            )
        if sub == "push":
            check_push(args, branch)


def check_file(path: str) -> None:
    name = Path(path).name
    if name.startswith(".env") and name != ".env.example":
        block(
            f"{name} 은 API 키 파일이라 수정할 수 없습니다. 설정 항목은 .env.example 에 추가하세요."
        )


def main() -> None:
    data = json.load(sys.stdin)
    tool = data.get("tool_name", "")
    tool_input = data.get("tool_input", {})
    if tool == "Bash":
        check_bash(tool_input.get("command", ""), data.get("cwd"))
    elif tool in {"Edit", "Write", "MultiEdit"}:
        check_file(tool_input.get("file_path", ""))


if __name__ == "__main__":
    main()
