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


def test_GPU는_주소가_없으면_연결_전(monkeypatch):
    assert status.gpu_status({}) == {"available": False,
                                     "message": "서버 감시 도구 연결 전 — host/.env에 GPU_STATUS_URL을 넣으면 보인다"}
    monkeypatch.setattr(status, "_get", lambda url, headers, timeout: {"gpu": 38, "vram_used": 12.7, "vram_total": 24, "x": 1})
    assert status.gpu_status({"GPU_STATUS_URL": "http://127.0.0.1:9100/gpu"}) == {
        "available": True, "gpu": 38, "vram_used": 12.7, "vram_total": 24}
