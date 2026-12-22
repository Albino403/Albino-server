"""시연 노트북 자동 배포 scripts/deploy_watch.py (#76). git·GitHub·서버는 가짜나 임시 저장소로."""

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
spec = importlib.util.spec_from_file_location("deploy_watch", SCRIPTS / "deploy_watch.py")
dw = importlib.util.module_from_spec(spec)
sys.modules["deploy_watch"] = dw
spec.loader.exec_module(dw)

OLD, NEW = "a" * 40, "b" * 40


# --- 순수 함수 ---


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/Albino403/Albino-server.git",
        "https://github.com/Albino403/Albino-server",
        "git@github.com:Albino403/Albino-server.git",
        "https://github.com/Albino403/Albino-server/",
    ],
)
def test_parse_slug(url):
    assert dw.parse_slug(url) == "Albino403/Albino-server"


def test_parse_slug_rejects_other_hosts():
    with pytest.raises(dw.DeployError):
        dw.parse_slug("https://gitlab.com/a/b.git")


def run(name, status="completed", conclusion="success", id=1):
    return {"name": name, "status": status, "conclusion": conclusion, "id": id}


UB, WIN = dw.REQUIRED_CHECKS


def test_ci_success_needs_every_required_check():
    assert dw.ci_state([run(UB), run(WIN)]) == "success"
    assert dw.ci_state([run(UB)]) == "pending"  # windows 가 아직 시작 전
    assert dw.ci_state([]) == "pending"


def test_ci_pending_and_failure():
    assert dw.ci_state([run(UB), run(WIN, status="in_progress", conclusion=None)]) == "pending"
    assert dw.ci_state([run(UB, conclusion="failure"), run(WIN)]) == "failure"
    # 하나가 진행 중이어도 다른 하나가 실패면 실패
    assert (
        dw.ci_state([run(UB, status="queued", conclusion=None), run(WIN, conclusion="cancelled")])
        == "failure"
    )


def test_ci_uses_latest_rerun_and_ignores_other_checks():
    runs = [run(UB, conclusion="failure", id=1), run(UB, id=5), run(WIN), run("lint", "failure")]
    assert dw.ci_state(runs) == "success"


def test_sync_command():
    assert dw.sync_command(["ocr"]) == ["uv", "sync", "--locked", "--group", "ocr"]
    assert dw.sync_command([]) == ["uv", "sync", "--locked"]


# --- 배포 흐름 (가짜 git·서버) ---


class FakeGit:
    def __init__(self, events, local=OLD, remote=NEW, ancestor=True, dirty=False):
        self.events, self.local, self.remote = events, local, remote
        self.ancestor, self._dirty = ancestor, dirty
        self.fetch_error = False
        self.ff_error = False

    def fetch(self):
        if self.fetch_error:
            raise subprocess.CalledProcessError(1, "git fetch")

    def head(self):
        return self.local

    def remote_head(self):
        return self.remote

    def is_ancestor(self, old, new):
        return self.ancestor

    def dirty(self):
        return self._dirty

    def fast_forward(self, sha):
        self.events.append(f"ff {sha[:1]}")
        if self.ff_error:
            raise subprocess.CalledProcessError(1, "git merge")
        self.local = sha

    def reset(self, sha):
        self.events.append(f"reset {sha[:1]}")
        self.local = sha


class FakeServer:
    def __init__(self, events, health=(True,)):
        self.events = events
        self.health = list(health)

    def start(self):
        self.events.append("start")

    def stop(self):
        self.events.append("stop")

    def healthy(self):
        ok = self.health.pop(0) if self.health else True
        self.events.append(f"healthy {ok}")
        return ok


@pytest.fixture
def make(tmp_path):
    def factory(ci="success", health=(True,), sync_fail_at=None, **git_kw):
        events = []
        git = FakeGit(events, **git_kw)
        server = FakeServer(events, health)
        calls = {"sync": 0, "ci": 0}

        def sync():
            calls["sync"] += 1
            events.append("sync")
            if sync_fail_at == calls["sync"]:
                raise subprocess.CalledProcessError(1, "uv sync")

        def check(sha):
            calls["ci"] += 1
            if isinstance(ci, Exception):
                raise ci
            return ci

        d = dw.Deployer(git, server, sync, check, pause_file=tmp_path / ".deploy-pause")
        return d, events, calls

    return factory


def test_deploys_new_commit_after_ci_passes(make):
    d, events, _ = make()
    assert d.tick() == "deployed"
    # Windows 는 실행 중인 서버가 패키지를 잡고 있으므로 sync 전에 멈춘다
    assert events == ["stop", "ff b", "sync", "start", "healthy True"]
    assert d.git.local == NEW
    assert d.tick() == "up-to-date"


def test_waits_while_ci_running(make):
    d, events, calls = make(ci="pending")
    assert d.tick() == "ci-pending"
    assert d.tick() == "ci-pending"
    assert events == [] and calls["ci"] == 2  # 다음 주기에 다시 확인


def test_ci_failure_is_not_retried(make):
    d, events, calls = make(ci="failure")
    assert d.tick() == "ci-failed"
    assert d.tick() == "known-bad"
    assert events == [] and calls["ci"] == 1


def test_ci_lookup_error_keeps_server(make):
    d, events, _ = make(ci=OSError("network down"))
    assert d.tick() == "ci-unknown"
    assert events == []


def test_rolls_back_when_health_fails(make):
    d, events, _ = make(health=(False, True))
    assert d.tick() == "rolled-back"
    assert events == [
        "stop",
        "ff b",
        "sync",
        "start",
        "healthy False",
        "stop",
        "reset a",
        "sync",
        "start",
        "healthy True",
    ]
    assert d.git.local == OLD
    assert d.tick() == "known-bad"  # 같은 커밋으로 다시 시도하지 않는다


def test_rolls_back_when_sync_fails(make):
    d, events, _ = make(sync_fail_at=1)
    assert d.tick() == "rolled-back"
    assert events[:3] == ["stop", "ff b", "sync"]
    assert events[-4:] == ["reset a", "sync", "start", "healthy True"]
    assert d.git.local == OLD


def test_rolls_back_when_fast_forward_fails(make):
    d, events, _ = make()
    d.git.ff_error = True
    assert d.tick() == "rolled-back"
    assert "sync" in events and events[-1] == "healthy True"


@pytest.mark.parametrize(
    ("git_kw", "outcome"),
    [
        ({"local": NEW}, "up-to-date"),
        ({"ancestor": False}, "diverged"),
        ({"dirty": True}, "dirty"),
    ],
)
def test_does_not_deploy(make, git_kw, outcome):
    d, events, calls = make(**git_kw)
    assert d.tick() == outcome
    assert events == [] and calls["ci"] == 0


def test_pause_file_stops_deploys(make, tmp_path):
    d, events, calls = make()
    (tmp_path / ".deploy-pause").write_text("")
    assert d.tick() == "paused"
    assert events == [] and calls["ci"] == 0
    (tmp_path / ".deploy-pause").unlink()
    assert d.tick() == "deployed"


def test_offline_keeps_server(make):
    d, events, _ = make()
    d.git.fetch_error = True
    assert d.tick() == "offline"
    assert events == []


def test_repeated_state_is_logged_once(make, capsys):
    d, _, _ = make(local=NEW)
    for _ in range(3):
        d.tick()
    assert capsys.readouterr().out.count("최신") == 1


# --- Git: 임시 저장소로 실제 git 명령 확인 ---


def git(cwd, *args):
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()


@pytest.fixture
def repos(tmp_path):
    """origin(bare) ← 작업자(dev) 가 푸시, 노트북(laptop) 이 받는다."""
    origin, dev, laptop = tmp_path / "origin.git", tmp_path / "dev", tmp_path / "laptop"
    git(tmp_path, "init", "--quiet", "--bare", "-b", "main", str(origin))
    git(tmp_path, "clone", "--quiet", str(origin), str(dev))
    git(dev, "checkout", "--quiet", "-b", "main")
    (dev / "app.txt").write_text("v1\n")
    git(dev, "add", ".")
    git(dev, "commit", "--quiet", "-m", "v1")
    git(dev, "push", "--quiet", "origin", "main")
    git(tmp_path, "clone", "--quiet", str(origin), str(laptop))
    return dev, laptop


def push_commit(dev, text):
    (dev / "app.txt").write_text(text)
    git(dev, "commit", "--quiet", "-am", text.strip())
    git(dev, "push", "--quiet", "origin", "main")
    return git(dev, "rev-parse", "HEAD")


def test_git_fast_forward_and_reset(repos):
    dev, laptop = repos
    g = dw.Git(laptop)
    old = g.head()
    new = push_commit(dev, "v2\n")
    g.fetch()
    assert g.remote_head() == new != old
    assert g.is_ancestor(old, new) and not g.is_ancestor(new, old)
    assert not g.dirty()

    g.fast_forward(new)
    assert g.head() == new and (laptop / "app.txt").read_text() == "v2\n"
    g.reset(old)
    assert g.head() == old and (laptop / "app.txt").read_text() == "v1\n"


def test_git_dirty_ignores_untracked_files(repos):
    _, laptop = repos
    g = dw.Git(laptop)
    (laptop / ".env").write_text("SECRET=not-a-real-key\n")  # 무시 파일·새 파일은 상관없다
    (laptop / ".deploy-pause").write_text("")
    assert not g.dirty()
    (laptop / "app.txt").write_text("local edit\n")
    assert g.dirty()


# --- Server.healthy ---


class ExitedProc:
    def poll(self):
        return 1


def test_healthy_false_when_server_exited():
    s = dw.Server(["x"], "http://127.0.0.1:9/api/v1/health", start_timeout=30)
    s.proc = ExitedProc()  # serve.py 점검 실패 등으로 끝남 → 기다리지 않는다
    assert s.healthy() is False


def test_healthy_false_after_timeout():
    s = dw.Server(["x"], "http://127.0.0.1:9/api/v1/health", start_timeout=0.2)
    assert s.healthy() is False
