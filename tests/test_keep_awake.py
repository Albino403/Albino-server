"""시연 서버 잠자기 막기·배터리·IP 변경 알림 (#133). 실제 caffeinate·pmset 은 부르지 않는다."""

import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import keep_awake  # noqa: E402
import serve  # noqa: E402

BATTERY = "Now drawing from 'Battery Power'\n -InternalBattery-0\t16%; discharging; 3:22 remaining"
AC = "Now drawing from 'AC Power'\n -InternalBattery-0\t80%; charging"


@pytest.mark.parametrize(
    ("output", "expected"),
    [(BATTERY, True), (AC, False), ("", None), ("something else", None)],
)
def test_parse_on_battery(output, expected):
    assert keep_awake.parse_on_battery(output) is expected


def test_keep_awake_runs_caffeinate_for_server_pid(monkeypatch):
    started = []
    monkeypatch.setattr(keep_awake, "is_macos", lambda: True)
    monkeypatch.setattr(keep_awake.shutil, "which", lambda name: "/usr/bin/caffeinate")
    monkeypatch.setattr(keep_awake.subprocess, "Popen", lambda args: started.append(args) or "p")
    assert keep_awake.keep_awake(1234) == "p"
    # 서버 pid 를 기다리므로 서버가 끝나면 caffeinate 도 끝난다
    assert started == [["/usr/bin/caffeinate", "-ims", "-w", "1234"]]


def test_keep_awake_does_nothing_off_macos_or_without_caffeinate(monkeypatch):
    monkeypatch.setattr(keep_awake.subprocess, "Popen", lambda args: pytest.fail("started"))
    monkeypatch.setattr(keep_awake, "is_macos", lambda: False)
    assert keep_awake.keep_awake(1) is None
    monkeypatch.setattr(keep_awake, "is_macos", lambda: True)
    monkeypatch.setattr(keep_awake.shutil, "which", lambda name: None)
    assert keep_awake.keep_awake(1) is None


def test_on_battery_is_none_off_macos(monkeypatch):
    monkeypatch.setattr(keep_awake, "is_macos", lambda: False)
    assert keep_awake.on_battery() is None


def test_ip_watcher_reports_only_changes():
    ips = iter(["192.168.0.116", "192.168.1.2", "192.168.1.2"])
    watcher = keep_awake.IpWatcher(8000, "192.168.0.116", get_ip=lambda: next(ips))
    assert watcher.check() is None  # 그대로
    message = watcher.check()
    assert "192.168.0.116 → 192.168.1.2" in message
    assert "192.168.1.2:8000" in message  # 앱 설정에 넣을 값
    assert watcher.check() is None


def test_ip_watcher_reports_lost_and_back():
    ips = iter([None, "192.168.1.2"])
    watcher = keep_awake.IpWatcher(8000, "192.168.0.116", get_ip=lambda: next(ips))
    assert "네트워크 연결이 끊겼다" in watcher.check()
    message = watcher.check()
    assert "없음 → 192.168.1.2" in message and "192.168.1.2:8000" in message


def test_watch_ip_prints_changes_until_stopped():
    stop = threading.Event()
    printed = []

    def out(message):
        printed.append(message)
        stop.set()

    watcher = keep_awake.IpWatcher(8000, "10.0.0.1", get_ip=lambda: "10.0.0.2")
    keep_awake.watch_ip(watcher, 0, stop, out=out)
    assert len(printed) == 1 and "10.0.0.1 → 10.0.0.2" in printed[0]


def statuses(checks):
    return {item: status for status, item, _ in checks}


def test_power_checks_on_macos(monkeypatch):
    monkeypatch.setattr(keep_awake, "is_macos", lambda: True)
    assert statuses(serve.power_checks(True, allow_sleep=False)) == {
        "잠자기": serve.OK,
        "전원": serve.WARN,
    }
    assert statuses(serve.power_checks(False, allow_sleep=True)) == {
        "잠자기": serve.WARN,
        "전원": serve.OK,
    }
    assert "전원" not in statuses(serve.power_checks(None, allow_sleep=False))


def test_power_checks_skipped_off_macos(monkeypatch):
    monkeypatch.setattr(keep_awake, "is_macos", lambda: False)
    assert serve.power_checks(True, allow_sleep=False) == []


def test_battery_is_only_a_warning(monkeypatch, capsys):
    # 배터리여도 시연은 할 수 있다 → --check 종료 코드는 0
    monkeypatch.setattr(keep_awake, "is_macos", lambda: True)
    monkeypatch.setattr(keep_awake, "on_battery", lambda: True)
    monkeypatch.setenv("MOCK_MODE", "true")
    assert serve.main(["--check"]) == 0
    assert "충전기를 연결하세요" in capsys.readouterr().out
