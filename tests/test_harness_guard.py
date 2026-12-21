"""에이전트 하네스: .claude/hooks/guard.py 가 위험한 명령만 막는지 확인."""

import importlib.util
import os
from pathlib import Path

import pytest

GUARD_PATH = Path(__file__).resolve().parent.parent / ".claude" / "hooks" / "guard.py"
spec = importlib.util.spec_from_file_location("guard", GUARD_PATH)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


def run(command: str, branch, monkeypatch, cwd: str = "/repo") -> bool:
    """차단되면 True. branch 는 문자열 또는 {폴더: 브랜치} 사전."""
    # Windows 에서는 경로가 \repo 처럼 바뀌므로 양쪽 모두 normpath 로 맞춰 찾는다
    branches = (
        {os.path.normpath(k): v for k, v in branch.items()} if isinstance(branch, dict) else None
    )
    monkeypatch.setattr(
        guard,
        "current_branch",
        lambda path=None: branches.get(os.path.normpath(path), "") if branches else branch,
    )
    try:
        guard.check_bash(command, cwd)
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


REPOS = {"/repo": "feat/3-x", "/other": "main", "/repo/sub": "feat/3-x"}


@pytest.mark.parametrize(
    "command",
    [
        "cd /other && git commit -m x",
        "cd ../other && git push",
        "git -C /other commit -m x",
    ],
)
def test_uses_branch_of_directory_where_git_runs(command, monkeypatch):
    # /repo 는 기능 브랜치지만 명령은 main 인 /other 에서 실행된다
    assert run(command, REPOS, monkeypatch, cwd="/repo")


@pytest.mark.parametrize(
    "command",
    [
        "cd /repo && git commit -m x",
        "git -C /repo push -u origin HEAD",
        "cd sub && git commit -m x",
    ],
)
def test_allows_feature_branch_even_if_cwd_is_main_repo(command, monkeypatch):
    # 작업 폴더(/other)는 main 이지만 명령은 기능 브랜치 저장소에서 실행된다
    assert not run(command, REPOS, monkeypatch, cwd="/other" if "sub" not in command else "/repo")


def test_main_reads_cwd_from_hook_input(monkeypatch):
    seen = {}
    monkeypatch.setattr(guard, "check_bash", lambda cmd, cwd=None: seen.update(cwd=cwd))
    monkeypatch.setattr(
        guard.sys,
        "stdin",
        __import__("io").StringIO(
            '{"tool_name": "Bash", "tool_input": {"command": "ls"}, "cwd": "/somewhere"}'
        ),
    )
    guard.main()
    assert seen["cwd"] == "/somewhere"


@pytest.mark.parametrize("path", [".env", "/repo/.env", "/repo/.env.local"])
def test_blocks_env_edit(path):
    with pytest.raises(SystemExit):
        guard.check_file(path)


@pytest.mark.parametrize("path", ["/repo/.env.example", "/repo/app/core/config.py"])
def test_allows_other_files(path):
    guard.check_file(path)
