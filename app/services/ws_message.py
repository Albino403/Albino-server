"""WebSocket 텍스트 메시지 읽기 (/stream, /audio-stream 공용)."""

import json


def parse_message(text: str) -> tuple[dict, str | None]:
    """JSON 메시지 → (본문, "type" 값). JSON 객체가 아니면 ({}, None)."""
    try:
        msg = json.loads(text)
    except json.JSONDecodeError:
        return {}, None
    if not isinstance(msg, dict):
        return {}, None
    kind = msg.get("type")
    return msg, kind if isinstance(kind, str) else None
