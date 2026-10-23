"""홈 · 모델 관리 화면의 상태: 모델 서버가 답하는지, 서버 GPU 숫자.

- 모델: 호스트가 쓰는 OpenAI 호환 주소(vLLM 또는 OpenAI)의 `/models`를 실제로 불러 본다.
- GPU: 아직 연결 전이다. 서버 감시 도구(#44)를 HTTP로 열어 `GPU_STATUS_URL`에 넣으면 그 숫자를 그대로 보인다.
  숫자를 지어내지 않는다: 주소가 없거나 읽지 못하면 `available: false`와 이유만 준다.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping

OPENAI_URL = "https://api.openai.com/v1"
GPU_FIELDS = ("gpu", "vram_used", "vram_total", "cpu", "ram", "name")  # 감시 도구가 줄 칸(있는 것만 쓴다)


def _get(url: str, headers: dict, timeout: float) -> dict:
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def probe_model(llm, timeout: float = 3) -> dict:
    """모델 이름 · 어디에 있는지 · 지금 답하는지."""
    name = getattr(llm, "model", None)
    base = (getattr(llm, "base_url", None) or OPENAI_URL).rstrip("/")
    where = urllib.parse.urlsplit(base).netloc
    if not name:
        return {"name": None, "where": where, "ok": False, "message": "host/.env에 OPENAI_MODEL이 없다"}
    try:
        _get(f"{base}/models", {"Authorization": f"Bearer {getattr(llm, 'api_key', '') or ''}"}, timeout)
    except urllib.error.HTTPError as e:
        return {"name": name, "where": where, "ok": False, "message": f"모델 서버 응답 {e.code}"}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return {"name": name, "where": where, "ok": False, "message": "응답 없음 — 모델 서버나 SSH 터널이 꺼져 있다"}
    return {"name": name, "where": where, "ok": True, "message": "응답함"}


def gpu_status(env: Mapping[str, str] = os.environ, timeout: float = 3) -> dict:
    url = env.get("GPU_STATUS_URL", "").strip()
    if not url:
        return {"available": False, "message": "서버 감시 도구 연결 전 — host/.env에 GPU_STATUS_URL을 넣으면 보인다"}
    try:
        data = _get(url, {}, timeout)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        return {"available": False, "message": f"감시 도구를 읽지 못했다: {e}"}
    return {"available": True, **{k: data[k] for k in GPU_FIELDS if k in data}}
