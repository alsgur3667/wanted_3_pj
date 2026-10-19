"""사람이 읽을 형태로 바꾸는 함수들.

CLI와 GUI가 같이 쓴다. 한쪽에만 두면 다른 쪽에서 다르게 표시된다.
PySide6를 import하지 않는다 (코어 규칙).
"""

from __future__ import annotations


def format_size(num_bytes: int) -> str:
    """바이트를 B / KB / MB / GB로. 1024 기준(이진 접두사)이다.

    1000 기준으로 바꾸면 윈도우 탐색기가 보여주는 숫자와 달라진다.
    """
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


def format_count(count: int) -> str:
    return f"{count:,}개"
