"""이 PC 의 네트워크 주소."""

import socket


def lan_ip() -> str | None:
    """같은 네트워크의 다른 기기가 접속할 이 PC 의 IP. UDP connect 는 패킷을 보내지 않는다."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
    except OSError:
        return None
    return None if ip.startswith("127.") else ip
