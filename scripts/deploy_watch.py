"""시연 노트북 자동 배포 (#76). main 에 머지되면 서버를 최신 코드로 다시 띄운다.

    uv run python scripts/deploy_watch.py                 # 서버 실행 + 1분마다 main 확인
    uv run python scripts/deploy_watch.py --offline       # serve.py --offline 으로 실행
    uv run python scripts/deploy_watch.py --groups ocr,stt --interval 30

시연 서버는 노트북 로컬 실행이라(#36) 클라우드 대신 노트북이 main 을 감시한다.
저장소가 공개라 노트북에 GitHub Actions 러너를 두지 않는다
(외부 PR 이 노트북에서 코드를 실행할 수 있음).

1. `scripts/serve.py` 를 자식 프로세스로 띄운다.
2. `--interval` 초마다 `git fetch origin main`. 새 커밋이 있으면
3. GitHub 의 CI(REQUIRED_CHECKS)가 모두 통과했는지 확인하고 (진행 중이면 다음에 다시)
4. 서버 중지 → `git merge --ff-only` → `uv sync --locked` → 서버 시작 → `/health` 확인.
5. 하나라도 실패하면 이전 커밋으로 되돌리고 이전 서버를 다시 띄운다. 그 커밋은 다시 시도하지 않는다.

- 저장소 폴더에 `.deploy-pause` 파일이 있으면 배포하지 않는다 (시연 중 재시작 방지).
- 커밋 안 된 변경(추적 중인 파일)이 있거나 main 과 갈라졌으면 배포하지 않는다.
- Windows 에서는 실행 중인 서버가 패키지 파일을 잡고 있어서, uv sync 전에 서버를 먼저 멈춘다.
- 이 스크립트는 표준 라이브러리만 쓴다 (uv sync 가 패키지를 바꿔도 감시는 계속 돈다).
- API 호출 한도: 토큰 없이 시간당 60회. 새 커밋이 있을 때만 부른다. 필요하면 환경 변수 GITHUB_TOKEN.
"""

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAUSE_FILE = ROOT / ".deploy-pause"
# main 브랜치 보호의 필수 체크와 같은 이름 (.github/workflows/ci.yml)
REQUIRED_CHECKS = ("check (ubuntu-latest)", "check (windows-latest)")


def log(message: str) -> None:
    print(f"[deploy {time.strftime('%H:%M:%S')}] {message}", flush=True)


class DeployError(Exception):
    pass


class Git:
    def __init__(self, root: Path = ROOT, run: Callable = subprocess.run) -> None:
        self.root = root
        self.run = run

    def _git(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        return self.run(["git", *args], cwd=self.root, capture_output=True, text=True, check=check)

    def fetch(self) -> None:
        self._git("fetch", "--quiet", "origin", "main")

    def head(self) -> str:
        return self._git("rev-parse", "HEAD").stdout.strip()

    def remote_head(self) -> str:
        return self._git("rev-parse", "origin/main").stdout.strip()

    def is_ancestor(self, old: str, new: str) -> bool:
        return self._git("merge-base", "--is-ancestor", old, new, check=False).returncode == 0

    def dirty(self) -> bool:
        """추적 중인 파일에 커밋 안 된 변경이 있는가 (.env 같은 무시 파일은 상관없다)."""
        return bool(self._git("status", "--porcelain", "--untracked-files=no").stdout.strip())

    def fast_forward(self, sha: str) -> None:
        self._git("merge", "--ff-only", "--quiet", sha)

    def reset(self, sha: str) -> None:
        # 배포 전에 작업 폴더가 깨끗한 것을 확인했으므로 되돌려도 잃는 변경이 없다
        self._git("reset", "--hard", "--quiet", sha)

    def repo_slug(self) -> str:
        return parse_slug(self._git("remote", "get-url", "origin").stdout.strip())


def parse_slug(url: str) -> str:
    """git 원격 주소 → owner/repo (https·ssh 모두)."""
    m = re.search(r"github\.com[:/](?P<slug>[^/]+/[^/]+?)(?:\.git)?/?$", url)
    if not m:
        raise DeployError(f"GitHub 저장소 주소가 아니다: {url}")
    return m.group("slug")


def ci_state(check_runs: list[dict], required: tuple[str, ...] = REQUIRED_CHECKS) -> str:
    """success | pending | failure. 같은 이름이 여러 번 돌았으면(재실행) 가장 최근 것만 본다."""
    latest: dict[str, dict] = {}
    for run in check_runs:
        name = run.get("name")
        if name in required and run.get("id", 0) >= latest.get(name, {}).get("id", -1):
            latest[name] = run
    state = "success"
    for name in required:
        run = latest.get(name)
        if run is None or run.get("status") != "completed":
            state = "pending" if state == "success" else state
        elif run.get("conclusion") != "success":
            return "failure"
    return state


def fetch_check_runs(slug: str, sha: str) -> list[dict]:
    req = urllib.request.Request(
        f"https://api.github.com/repos/{slug}/commits/{sha}/check-runs?per_page=100",
        headers={"Accept": "application/vnd.github+json", "User-Agent": "albino-deploy-watch"},
    )
    if token := os.environ.get("GITHUB_TOKEN"):
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.load(resp)["check_runs"]


class Server:
    """serve.py 를 자식 프로세스로 실행한다."""

    def __init__(self, cmd: list[str], health_url: str, start_timeout: float) -> None:
        self.cmd = cmd
        self.health_url = health_url
        self.start_timeout = start_timeout
        self.proc: subprocess.Popen | None = None

    def start(self) -> None:
        log("서버 시작: " + " ".join(self.cmd[1:]))
        self.proc = subprocess.Popen(self.cmd, cwd=ROOT)

    def stop(self) -> None:
        if self.proc is None or self.proc.poll() is not None:
            return
        log("서버 중지")
        self.proc.terminate()
        try:
            self.proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()

    def healthy(self) -> bool:
        """/health 가 200 이 될 때까지 기다린다. 모델 로드에 수십 초 걸릴 수 있다."""
        deadline = time.monotonic() + self.start_timeout
        while time.monotonic() < deadline:
            if self.proc is not None and self.proc.poll() is not None:
                return False  # 점검 실패·오류로 서버가 끝났다
            try:
                with urllib.request.urlopen(self.health_url, timeout=3) as resp:
                    if resp.status == 200:
                        return True
            except (urllib.error.URLError, OSError):
                pass
            time.sleep(1)
        return False


class Deployer:
    def __init__(
        self,
        git: Git,
        server,
        sync: Callable[[], None],
        ci: Callable[[str], str],
        pause_file: Path = PAUSE_FILE,
    ) -> None:
        self.git = git
        self.server = server
        self.sync = sync
        self.ci = ci
        self.pause_file = pause_file
        self.bad: set[str] = set()  # CI 실패·배포 실패한 커밋. 다시 시도하지 않는다
        self.last = ""

    def _note(self, outcome: str, message: str) -> str:
        """같은 상태가 반복되면 한 번만 출력한다."""
        if outcome != self.last:
            log(message)
        self.last = outcome
        return outcome

    def tick(self) -> str:
        if self.pause_file.exists():
            return self._note("paused", f"{self.pause_file.name} 있음 → 배포 멈춤")
        try:
            self.git.fetch()
        except subprocess.CalledProcessError:
            return self._note("offline", "git fetch 실패 (인터넷?) → 지금 서버 유지")
        local, remote = self.git.head(), self.git.remote_head()
        if local == remote:
            return self._note("up-to-date", f"최신 ({local[:7]})")
        if remote in self.bad:
            return self._note("known-bad", f"{remote[:7]} 은 실패한 커밋 → 다음 커밋까지 대기")
        if not self.git.is_ancestor(local, remote):
            return self._note("diverged", "지금 커밋이 main 에 없다 (다른 브랜치?) → 배포 안 함")
        if self.git.dirty():
            return self._note("dirty", "커밋 안 된 변경이 있다 → 배포 안 함")
        try:
            state = self.ci(remote)
        except (urllib.error.URLError, OSError, KeyError, ValueError) as exc:
            return self._note("ci-unknown", f"CI 결과 확인 실패 ({exc}) → 다음에 다시")
        if state == "pending":
            return self._note("ci-pending", f"{remote[:7]} CI 진행 중 → 기다림")
        if state == "failure":
            self.bad.add(remote)
            return self._note("ci-failed", f"{remote[:7]} CI 실패 → 배포 안 함")
        return self.deploy(local, remote)

    def deploy(self, old: str, new: str) -> str:
        log(f"배포 시작 {old[:7]} → {new[:7]}")
        self.server.stop()
        try:
            self.git.fast_forward(new)
            self.sync()
            self.server.start()
            if not self.server.healthy():
                raise DeployError("서버가 /health 에 응답하지 않는다")
        except (subprocess.CalledProcessError, DeployError) as exc:
            self.bad.add(new)
            log(f"배포 실패: {exc} → {old[:7]} 로 되돌림")
            self.rollback(old)
            self.last = "rolled-back"
            return "rolled-back"
        log(f"배포 완료 {new[:7]}")
        self.last = "deployed"
        return "deployed"

    def rollback(self, old: str) -> None:
        self.server.stop()
        try:
            self.git.reset(old)
            self.sync()
        except subprocess.CalledProcessError as exc:
            log(f"되돌리기 중 오류: {exc} → 저장소 상태를 직접 확인하세요")
        self.server.start()
        if self.server.healthy():
            log(f"이전 버전({old[:7]})으로 서버 복구")
        else:
            log("❌ 이전 버전도 서버가 뜨지 않는다. 직접 확인하세요")


def sync_command(groups: list[str]) -> list[str]:
    cmd = ["uv", "sync", "--locked"]
    for group in groups:
        cmd += ["--group", group]
    return cmd


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="main 머지 시 시연 서버 자동 갱신 (#76)")
    ap.add_argument("--interval", type=float, default=60, help="main 확인 주기(초)")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--groups", default="ocr", help="uv sync 의존성 그룹 (쉼표). 예: ocr,stt")
    ap.add_argument("--offline", action="store_true", help="serve.py --offline 으로 실행")
    ap.add_argument("--start-timeout", type=float, default=180, help="서버 시작 대기(초)")
    args = ap.parse_args(argv)

    groups = [g for g in args.groups.split(",") if g]
    serve = [sys.executable, str(ROOT / "scripts" / "serve.py"), "--port", str(args.port)]
    if args.offline:
        serve.append("--offline")
    server = Server(serve, f"http://127.0.0.1:{args.port}/api/v1/health", args.start_timeout)
    git = Git()
    slug = git.repo_slug()

    def sync() -> None:
        log("의존성 맞추기: " + " ".join(sync_command(groups)))
        subprocess.run(sync_command(groups), cwd=ROOT, check=True)

    deployer = Deployer(git, server, sync, lambda sha: ci_state(fetch_check_runs(slug, sha)))
    log(f"{slug} main 감시 시작 (주기 {args.interval:.0f}초, 멈추려면 {PAUSE_FILE.name} 파일)")
    # 종료 신호로 끝나도 finally 에서 서버를 같이 끈다 (안 그러면 서버만 남아 포트를 잡는다)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        server.start()
        if not server.healthy():
            log("⚠️ 서버가 아직 /health 에 응답하지 않는다. serve.py 출력을 확인하세요")
        while True:
            time.sleep(args.interval)
            try:
                deployer.tick()
            except Exception as exc:  # noqa: BLE001 — 감시는 죽지 않고 계속 돈다
                log(f"예상 못 한 오류: {exc!r}")
    except KeyboardInterrupt:
        log("종료")
    finally:
        server.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
