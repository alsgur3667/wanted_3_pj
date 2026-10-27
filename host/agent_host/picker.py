"""Windows 파일 고르기 창을 호스트가 띄운다.

앱(Flutter)에 파일 고르기 플러그인을 넣으면 Windows 개발자 모드 없이는 빌드가 막힌다(10/19).
호스트는 같은 PC에서 돌므로, 표준 라이브러리 tkinter 창을 따로 띄워 고른 경로만 돌려준다.
호스트 서버를 막지 않게 별도 프로세스로 띄운다.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

SCRIPT = r"""
import json, sys, tkinter as tk
from tkinter import filedialog
root = tk.Tk(); root.withdraw(); root.attributes("-topmost", True)
if sys.argv[1] == "folder":
    p = filedialog.askdirectory(title="폴더 고르기", parent=root)
    out = [p] if p else []
elif sys.argv[1] == "audio":
    p = filedialog.askopenfilename(title="회의 녹음 고르기", parent=root,
               filetypes=[("녹음", "*.m4a *.mp3 *.wav *.webm *.ogg")])
    out = [p] if p else []
else:
    out = list(filedialog.askopenfilenames(title="이미지 고르기", parent=root,
               filetypes=[("이미지", "*.png *.jpg *.jpeg *.bmp *.webp *.gif")]))
print(json.dumps(out))
"""


def pick(kind: str, timeout: float = 600) -> list[str]:
    """kind: images · folder · audio(녹음 하나). 취소하면 빈 목록."""
    if kind not in ("images", "folder", "audio"):
        raise ValueError(f"모르는 종류: {kind}")
    try:
        done = subprocess.run([sys.executable, "-c", SCRIPT, kind], capture_output=True, text=True,
                              encoding="utf-8", timeout=timeout,
                              env={**os.environ, "PYTHONIOENCODING": "utf-8"})  # 한글 경로
        paths = json.loads(done.stdout.strip() or "[]")
    except (subprocess.TimeoutExpired, ValueError):
        return []
    return [os.path.normpath(p) for p in paths]
