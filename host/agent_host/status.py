"""홈 · 모델 관리 화면의 상태: 모델 서버가 답하는지, 서버 GPU 숫자.

- 모델: 호스트가 쓰는 OpenAI 호환 주소(vLLM 또는 OpenAI)의 `/models`를 실제로 불러 본다.
- GPU: `GPU_STATUS_SSH`(예: wanted-server)가 있으면 호스트가 SSH 키로 서버에 직접 물어본다(nvidia-smi · free · vmstat).
  서버에 새로 띄우는 것이 없다. 또는 숫자를 주는 HTTP 주소를 `GPU_STATUS_URL`에 넣는다.
  숫자를 지어내지 않는다: 설정이 없거나 읽지 못하면 `available: false`와 이유만 준다.
"""

from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping

OPENAI_URL = "https://api.openai.com/v1"
GPU_FIELDS = ("gpu", "vram_used", "vram_total", "cpu", "ram", "name", "index")  # 감시 도구가 줄 칸(있는 것만 쓴다)
SSH_CACHE_SECONDS = 10  # 홈을 여러 번 열어도 서버에 자주 묻지 않는다

# 서버에서 읽기만 하는 명령: 우리 GPU 한 장의 이름 · 사용률 · 메모리, 서버 RAM(MB), CPU 사용률(1초 평균)
SSH_SCRIPT = (
    "export LC_ALL=C; "  # 서버가 한국어 설정이라 free가 «메모리:»로 나온다
    "nvidia-smi -i {index} --query-gpu=name,utilization.gpu,memory.used,memory.total --format=csv,noheader,nounits; "
    "free -m | awk '/^Mem:/{{print $3, $2}}'; "
    "vmstat 1 2 | tail -1 | awk '{{print 100-$15}}'"
)


def _get(url: str, headers: dict, timeout: float) -> dict:
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout) as r:
        return json.loads(r.read() or b"{}")


def probe_model(llm, timeout: float = 3) -> dict:
    """모델 이름 · 어디에 있는지 · 지금 답하는지. 주소가 없는 모델(내 PC CLI)은 스스로 답한다."""
    probe = getattr(llm, "probe", None)
    if callable(probe):
        return probe()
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


def parse_ssh(output: str, index: str) -> dict:
    """SSH_SCRIPT 출력 세 줄 → 화면 숫자. 형식이 다르면 ValueError."""
    lines = [line.strip() for line in output.strip().splitlines() if line.strip()]
    if len(lines) < 3:
        raise ValueError(f"서버 응답이 짧다: {output.strip()[:120]}")
    name, util, used, total = [part.strip() for part in lines[0].split(",")]
    ram_used, ram_total = (float(v) for v in lines[1].split())
    return {
        "name": name.replace("NVIDIA GeForce ", ""),
        "index": index,
        "gpu": int(float(util)),
        "vram_used": round(float(used) / 1024, 1),
        "vram_total": round(float(total) / 1024, 1),
        "ram": round(ram_used / ram_total * 100),
        "cpu": round(float(lines[2])),
    }


_ssh_cache: dict[tuple, tuple[float, dict]] = {}


def gpu_via_ssh(host: str, index: str, run=subprocess.run, clock=time.monotonic, timeout: float = 15) -> dict:
    key = (host, index)
    cached = _ssh_cache.get(key)
    if cached and clock() - cached[0] < SSH_CACHE_SECONDS:
        return cached[1]
    try:
        done = run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", host, SSH_SCRIPT.format(index=index)],
                   capture_output=True, text=True, encoding="utf-8", timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"available": False, "message": f"서버에 SSH로 묻지 못했다: {e}"}
    if done.returncode != 0:
        reason = (done.stderr or done.stdout).strip().splitlines()[-1:] or ["알 수 없는 오류"]
        return {"available": False, "message": f"서버 GPU를 읽지 못했다: {reason[0][:160]}"}
    try:
        out = {"available": True, **parse_ssh(done.stdout, index)}
    except ValueError as e:
        return {"available": False, "message": str(e)}
    _ssh_cache[key] = (clock(), out)
    return out


def gpu_status(env: Mapping[str, str] = os.environ, timeout: float = 3) -> dict:
    ssh_host = env.get("GPU_STATUS_SSH", "").strip()
    if ssh_host:
        return gpu_via_ssh(ssh_host, env.get("GPU_STATUS_INDEX", "1").strip() or "1")
    url = env.get("GPU_STATUS_URL", "").strip()
    if not url:
        return {"available": False, "message": "서버 GPU 연결 전 — host/.env에 GPU_STATUS_SSH(예: wanted-server)를 넣으면 보인다"}
    try:
        data = _get(url, {}, timeout)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        return {"available": False, "message": f"감시 도구를 읽지 못했다: {e}"}
    return {"available": True, **{k: data[k] for k in GPU_FIELDS if k in data}}
