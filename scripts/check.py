"""저장소 검증 명령 하나로 통일: 포맷 → 린트 → 테스트.

    uv run python scripts/check.py          # 검사만
    uv run python scripts/check.py --fix    # 포맷·자동 수정 후 검사

사람, AI 에이전트 hook, (나중에) CI 가 모두 이 스크립트를 쓴다.
"""

import subprocess
import sys

FIX = "--fix" in sys.argv

STEPS = [
    ["ruff", "format", "."] if FIX else ["ruff", "format", "--check", "."],
    ["ruff", "check", "--fix", "."] if FIX else ["ruff", "check", "."],
    ["pytest", "-q"],
]


def main() -> int:
    for cmd in STEPS:
        print(f"$ {' '.join(cmd)}", flush=True)
        result = subprocess.run([sys.executable, "-m", *cmd])
        if result.returncode != 0:
            print(f"\n✗ 실패: {' '.join(cmd)}", file=sys.stderr)
            return result.returncode
    print("\n✓ format / lint / test 통과")
    return 0


if __name__ == "__main__":
    sys.exit(main())
