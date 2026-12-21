"""에이전트 하네스: .claude/hooks/guard.py 가 위험한 명령만 막는지 확인."""

import importlib.util
from pathlib import Path

import pytest

GUARD_PATH = Path(__file__).resolve().parent.parent / ".claude" / "hooks" / "guard.py"
spec = importlib.util.spec_from_file_location("guard", GUARD_PATH)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


def run(command: str, branch: str, monkeypatch) -> bool:
    """차단되면 True."""
    monkeypatch.setattr(guard, "current_branch", lambda: branch)
    try:
        guard.check_bash(command)
    except SystemExit as exc:
        assert exc.code == 2
        return True
    return False


@pytest.mark.parametrize(
    "command",
    [
        "git commit -m 'x'",
        "git push",
        "git push -u origin HEAD",
        "cd repo && git add -A && git commit -m x",
    ],
)
def test_blocks_commit_and_push_on_main(command, monkeypatch):
    assert run(command, "main", monkeypatch)


@pytest.mark.parametrize(
    "command",
    [
        "git push origin main",
        "git push origin HEAD:main",
        "git push origin feat/1:refs/heads/main",
        "git push --force origin feat/1-ocr",
        "git push -f",
        "git push origin +feat/1-ocr",
        "git commit --no-verify -m x",
        "gh pr merge 2 --squash",
    ],
)
def test_blocks_dangerous_commands_on_feature_branch(command, monkeypatch):
    assert run(command, "feat/1-ocr", monkeypatch)


@pytest.mark.parametrize(
    "command",
    [
        "git commit -m 'OCR PoC (#1)'",
        "git push -u origin HEAD",
        "git push -u origin feat/1-ocr",
        "git switch main && git pull && git switch -c feat/5-dedup",
        "git log main..HEAD && git push",
        "echo 'git push origin main 은 금지'",
        "gh pr create --base main --title x",
        "git -C repo push origin feat/1-ocr",
    ],
)
def test_allows_normal_workflow(command, monkeypatch):
    assert not run(command, "feat/1-ocr", monkeypatch)


def test_allows_reading_on_main(monkeypatch):
    assert not run("git switch main && git pull && git log --oneline", "main", monkeypatch)


@pytest.mark.parametrize("path", [".env", "/repo/.env", "/repo/.env.local"])
def test_blocks_env_edit(path):
    with pytest.raises(SystemExit):
        guard.check_file(path)


@pytest.mark.parametrize("path", ["/repo/.env.example", "/repo/app/core/config.py"])
def test_allows_other_files(path):
    guard.check_file(path)
