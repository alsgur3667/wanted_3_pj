"""모델 · GPU 상태: 실제로 물어보고, 모르면 지어내지 않고 이유만 준다."""

from __future__ import annotations

import urllib.error

from agent_host import status
from agent_host.llm import FakeLLM, OpenAILLM


def test_모델이_답하면_이름과_어디인지(monkeypatch):
    seen = {}

    def fake_get(url, headers, timeout):
        seen["url"], seen["auth"] = url, headers["Authorization"]
        return {"data": []}

    monkeypatch.setattr(status, "_get", fake_get)
    out = status.probe_model(OpenAILLM("local-vllm", "qwen", "http://127.0.0.1:8210/v1/"))
    assert out == {"name": "qwen", "where": "127.0.0.1:8210", "ok": True, "message": "응답함"}
    assert seen == {"url": "http://127.0.0.1:8210/v1/models", "auth": "Bearer local-vllm"}


def test_모델_서버가_꺼져_있으면_이유를(monkeypatch):
    def down(url, headers, timeout):
        raise urllib.error.URLError("refused")

    monkeypatch.setattr(status, "_get", down)
    out = status.probe_model(OpenAILLM("k", "qwen", None))
    assert out["ok"] is False and "꺼져" in out["message"] and out["where"] == "api.openai.com"


def test_모델_이름이_없으면_설정_안내():
    assert "OPENAI_MODEL" in status.probe_model(FakeLLM([]))["message"]


def test_GPU는_설정이_없으면_연결_전(monkeypatch):
    assert status.gpu_status({}) == {"available": False,
                                     "message": "서버 GPU 연결 전 — host/.env에 GPU_STATUS_SSH(예: wanted-server)를 넣으면 보인다"}
    monkeypatch.setattr(status, "_get", lambda url, headers, timeout: {"gpu": 38, "vram_used": 12.7, "vram_total": 24, "x": 1})
    assert status.gpu_status({"GPU_STATUS_URL": "http://127.0.0.1:9100/gpu"}) == {
        "available": True, "gpu": 38, "vram_used": 12.7, "vram_total": 24}


class Done:
    def __init__(self, code=0, out="", err=""):
        self.returncode, self.stdout, self.stderr = code, out, err


SERVER_OUT = "NVIDIA GeForce RTX 4090, 38, 12698, 24564\n6431 64000\n24\n"


def test_SSH_출력을_화면_숫자로():
    assert status.parse_ssh(SERVER_OUT, "1") == {
        "name": "RTX 4090", "index": "1", "gpu": 38, "vram_used": 12.4, "vram_total": 24.0, "ram": 10, "cpu": 24}


def test_SSH로_우리_GPU만_읽고_10초_동안은_다시_묻지_않는다():
    status._ssh_cache.clear()
    calls, now = [], [100.0]

    def run(cmd, **kw):
        calls.append(cmd)
        return Done(out=SERVER_OUT)

    out = status.gpu_via_ssh("wanted-server", "1", run=run, clock=lambda: now[0])
    assert out["available"] and out["gpu"] == 38
    assert calls[0][:5] == ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5"] and calls[0][5] == "wanted-server"
    assert "nvidia-smi -i 1 " in calls[0][6] and "LC_ALL=C" in calls[0][6]
    now[0] += 5
    status.gpu_via_ssh("wanted-server", "1", run=run, clock=lambda: now[0])
    now[0] += 6
    status.gpu_via_ssh("wanted-server", "1", run=run, clock=lambda: now[0])
    assert len(calls) == 2


def test_SSH가_실패하면_이유만():
    status._ssh_cache.clear()
    out = status.gpu_via_ssh("wanted-server", "1", run=lambda cmd, **kw: Done(255, err="Permission denied (publickey)."))
    assert out == {"available": False, "message": "서버 GPU를 읽지 못했다: Permission denied (publickey)."}
    out = status.gpu_via_ssh("x", "1", run=lambda cmd, **kw: Done(out="couldn't communicate"))
    assert out["available"] is False and "짧다" in out["message"]


def test_SSH_설정이_URL보다_먼저(monkeypatch):
    monkeypatch.setattr(status, "gpu_via_ssh", lambda host, index: {"available": True, "host": host, "index": index})
    assert status.gpu_status({"GPU_STATUS_SSH": "wanted-server", "GPU_STATUS_URL": "http://x"}) == {
        "available": True, "host": "wanted-server", "index": "1"}
    assert status.gpu_status({"GPU_STATUS_SSH": "s", "GPU_STATUS_INDEX": "0"})["index"] == "0"
