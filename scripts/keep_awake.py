"""시연 서버가 도는 동안 Mac 이 잠들지 않게 하고, 배터리·IP 변경을 알린다 (#133).

2026-12-28 교내 대회에서 Mac 이 배터리로 1분마다 잠들어(pmset `sleep 1`) 앱 연결이 끊겼고,
깨어나며 와이파이에 다시 붙어 IP 도 바뀌었다. serve.py 가 이 모듈을 쓴다.
"""

import shutil
import subprocess
import sys
import threading
from collections.abc import Callable

from app.services.network import lan_ip


def is_macos() -> bool:
    return sys.platform == "darwin"


def keep_awake(pid: int) -> subprocess.Popen | None:
    """pid 프로세스가 살아 있는 동안 잠자기를 막는다. macOS 가 아니거나 caffeinate 가 없으면 None.

    -i 유휴 잠자기, -m 디스크 잠자기, -s 시스템 잠자기(전원 연결 때)를 막는다.
    -w 로 서버 프로세스를 기다리므로 서버가 어떻게 끝나든 같이 끝난다.
    화면 꺼짐은 막지 않는다 (서버에는 상관없다). 덮개를 닫으면 그래도 잠든다.
    """
    if not is_macos():
        return None
    caffeinate = shutil.which("caffeinate")
    if caffeinate is None:
        return None
    return subprocess.Popen([caffeinate, "-ims", "-w", str(pid)])


def parse_on_battery(pmset_output: str) -> bool | None:
    """`pmset -g batt` 출력의 첫 줄로 배터리 사용 중인지. 알 수 없으면 None."""
    first = pmset_output.splitlines()[0] if pmset_output else ""
    if "'Battery Power'" in first:
        return True
    if "'AC Power'" in first:
        return False
    return None


def on_battery() -> bool | None:
    """macOS 에서 배터리로 돌고 있는지. 다른 OS 거나 확인하지 못하면 None."""
    if not is_macos():
        return None
    try:
        out = subprocess.run(
            ["pmset", "-g", "batt"], capture_output=True, text=True, timeout=5, check=False
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return parse_on_battery(out)


def app_address(ip: str, port: int) -> str:
    """앱 설정 > 번역 서버 > 서버 주소에 넣을 값."""
    return f"{ip}:{port}"


class IpWatcher:
    """이 PC 의 IP 가 바뀌었는지 본다. check() 를 주기적으로 부른다."""

    def __init__(self, port: int, current: str | None, get_ip: Callable[[], str | None] = lan_ip):
        self.port = port
        self.current = current
        self._get_ip = get_ip

    def check(self) -> str | None:
        """바뀌었으면 터미널에 띄울 안내, 그대로면 None."""
        ip = self._get_ip()
        if ip == self.current:
            return None
        old, self.current = self.current, ip
        if ip is None:
            return (
                f"\n⚠️  네트워크 연결이 끊겼다 (이전 IP {old}). 와이파이를 확인하세요.\n"
                "    Mac 이 잠들었다 깼다면 다시 연결된 뒤 새 주소를 알려 준다.\n"
            )
        line = "=" * 60
        return (
            f"\n{line}\n"
            f"⚠️  이 PC 의 IP 가 바뀌었다: {old or '없음'} → {ip}\n"
            f"    앱 설정 > 번역 서버 > 서버 주소에 넣을 값: {app_address(ip, self.port)}\n"
            f"{line}\n"
        )


def watch_ip(
    watcher: IpWatcher,
    interval: float,
    stop: threading.Event,
    out: Callable[[str], None] = lambda s: print(s, flush=True),
) -> None:
    """stop 이 켜질 때까지 interval 초마다 IP 를 확인한다. 데몬 스레드에서 돌린다."""
    while not stop.wait(interval):
        message = watcher.check()
        if message:
            out(message)
