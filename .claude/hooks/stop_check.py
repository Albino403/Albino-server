"""Stop: 코드가 바뀐 상태로 작업을 끝내려 하면 scripts/check.py 를 실행한다.

실패하면 exit 2 로 종료를 막고 오류를 에이전트에게 돌려줘서 스스로 고치게 한다.
코드 변경이 없는 대화(질문·답변)에서는 아무것도 하지 않는다.
"""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CODE_SUFFIXES = {".py", ".toml"}


def git(*args: str) -> list[str]:
    out = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=10)
    return [ln for ln in out.stdout.splitlines() if ln.strip()]


def has_code_changes() -> bool:
    changed = [ln[3:] for ln in git("status", "--porcelain")]
    if not changed:
        # 이미 커밋했어도 main 과 다르면 검사 (merge-base 기준)
        base = git("merge-base", "HEAD", "origin/main")
        if base:
            changed = git("diff", "--name-only", base[0], "HEAD")
    return any(Path(p.strip('"')).suffix in CODE_SUFFIXES for p in changed)


def main() -> None:
    data = json.load(sys.stdin)
    if data.get("stop_hook_active") or not has_code_changes():
        return

    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "check.py")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=600,
    )
    if result.returncode != 0:
        tail = "\n".join((result.stdout + result.stderr).splitlines()[-40:])
        print(
            "[check] scripts/check.py 실패. 고친 뒤 다시 끝내세요.\n"
            "(포맷 문제는 'uv run python scripts/check.py --fix')\n\n" + tail,
            file=sys.stderr,
        )
        sys.exit(2)


if __name__ == "__main__":
    main()
