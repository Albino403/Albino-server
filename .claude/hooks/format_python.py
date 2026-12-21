"""PostToolUse: 파이썬 파일을 수정하면 바로 ruff format + 자동 수정.

자동으로 못 고친 린트 오류가 남으면 exit 2 로 에이전트에게 알려 바로 고치게 한다.
"""

import json
import subprocess
import sys
from pathlib import Path


def ruff(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", "ruff", *args], capture_output=True, text=True, timeout=60
    )


def main() -> None:
    data = json.load(sys.stdin)
    path = Path(data.get("tool_input", {}).get("file_path", ""))
    if path.suffix != ".py" or not path.exists():
        return

    ruff("format", str(path))
    ruff("check", "--fix", "--quiet", str(path))
    result = ruff("check", "--output-format", "concise", str(path))
    if result.returncode != 0:
        print(
            f"[ruff] {path.name} 에 자동으로 고칠 수 없는 오류:\n{result.stdout}", file=sys.stderr
        )
        sys.exit(2)


if __name__ == "__main__":
    main()
