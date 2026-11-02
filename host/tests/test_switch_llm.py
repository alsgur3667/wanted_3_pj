"""모델 전환(서버 · GPT · 자동) — 기본은 서버, 서버가 안 되면 GPT(PRD REQ-07, 11/02)."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from agent_host.llm import FakeLLM, LLMError, OpenAILLM, SwitchLLM, TurnEnd, models_from_env


class Down:
    """첫 조각 전에 실패하는 모델(서버 · 터널이 꺼짐)."""

    def __init__(self, retryable=True, after_text=False):
        self.model, self.base_url, self.api_key = "qwen", "http://127.0.0.1:8210/v1", "EMPTY"
        self.retryable, self.after_text, self.calls = retryable, after_text, 0

    async def stream(self, messages, tools, meta=None):
        self.calls += 1
        if self.after_text:
            yield "앞부분"
        raise LLMError("모델 서버에 연결할 수 없다", retryable=self.retryable)


def _gpt(text="GPT 답"):
    m = FakeLLM([TurnEnd(text, [])] * 3)
    m.model, m.base_url, m.api_key = "gpt-5.6-luna", None, "sk-test"
    return m


def _server(text="서버 답"):
    m = FakeLLM([TurnEnd(text, [])] * 3)
    m.model, m.base_url, m.api_key = "qwen", "http://127.0.0.1:8210/v1", "EMPTY"
    return m


def _drain(llm):
    async def go():
        return [p async for p in llm.stream([{"role": "user", "content": "안녕"}], [])]
    return asyncio.run(go())


def test_choice_picks_that_model():
    sw = SwitchLLM({"server": _server(), "gpt": _gpt()}, "server")
    assert _drain(sw)[-1].text == "서버 답" and sw.used == "server"
    sw.set_choice("gpt")
    assert _drain(sw)[-1].text == "GPT 답" and sw.used == "gpt"
    assert sw.model == "gpt-5.6-luna"            # 상태 확인 · 기록은 지금 고른 모델을 본다


def test_auto_falls_back_to_gpt_when_server_is_down():
    down = Down()
    sw = SwitchLLM({"server": down, "gpt": _gpt()}, "auto")
    assert _drain(sw)[-1].text == "GPT 답" and sw.used == "gpt" and down.calls == 1
    assert sw.model == "qwen"                     # 자동은 서버가 먼저다


def test_auto_does_not_switch_after_text_started():
    sw = SwitchLLM({"server": Down(after_text=True), "gpt": _gpt()}, "auto")
    with pytest.raises(LLMError):
        _drain(sw)                                # 답이 일부 나간 뒤 바꾸면 두 답이 섞인다


def test_auto_does_not_switch_on_settings_error():
    sw = SwitchLLM({"server": Down(retryable=False), "gpt": _gpt()}, "auto")
    with pytest.raises(LLMError):
        _drain(sw)                                # 설정 오류는 고칠 일이라 숨기지 않는다


def test_server_choice_does_not_fall_back():
    sw = SwitchLLM({"server": Down(), "gpt": _gpt()}, "server")
    with pytest.raises(LLMError):
        _drain(sw)


def test_options_and_bad_choice():
    sw = SwitchLLM({"server": _server(), "gpt": _gpt()}, "server")
    assert [o["id"] for o in sw.options()] == ["server", "gpt", "auto"]
    assert sw.options()[0]["where"] == "127.0.0.1:8210" and sw.options()[1]["where"] == "api.openai.com"
    with pytest.raises(ValueError):
        sw.set_choice("claude")
    only = SwitchLLM({"gpt": _gpt()}, "server")   # 서버 설정이 없으면 있는 것으로
    assert only.choice == "gpt" and [o["id"] for o in only.options()] == ["gpt"]
    with pytest.raises(ValueError):
        only.set_choice("auto")                   # 자동은 둘 다 있을 때만


def test_models_from_env():
    assert models_from_env({"OPENAI_MODEL": "gpt-5.6-luna"}) is None          # 새 값이 없으면 예전 한 벌 그대로
    models, choice = models_from_env({"LLM_SERVER_BASE_URL": "http://127.0.0.1:8210/v1", "LLM_GPT_API_KEY": "sk-x"})
    assert choice == "server" and set(models) == {"server", "gpt"}
    assert models["server"].model == "cyankiwi/Qwen3-VL-8B-Instruct-AWQ-4bit" and models["server"].api_key == "EMPTY"
    assert models["gpt"].model == "gpt-5.6-luna" and models["gpt"].reasoning_effort == "none"
    assert models["gpt"].base_url is None
    _, choice = models_from_env({"LLM_SERVER_BASE_URL": "http://x/v1", "LLM_GPT_API_KEY": "sk-x", "LLM_DEFAULT": "gpt"})
    assert choice == "gpt"


def test_empty_openai_base_url_still_goes_to_openai(monkeypatch):
    """OPENAI_BASE_URL= (빈 값)이면 OpenAI 라이브러리가 빈 주소로 보내 «Connection error»가 났다(11/02)."""
    import openai

    seen = {}

    class Client:
        def __init__(self, **kw):
            seen.update(kw)

    monkeypatch.setenv("OPENAI_BASE_URL", "")
    monkeypatch.setattr(openai, "AsyncOpenAI", Client)
    llm = OpenAILLM("sk-x", "gpt-5.6-luna", "")
    with pytest.raises(Exception):
        _drain(llm)                               # 가짜 클라이언트라 부르기에서 실패한다. 만들 때 넘긴 주소만 본다
    assert seen["base_url"] == "https://api.openai.com/v1" and llm.base_url is None


def _app(tmp_path, llm):
    from pathlib import Path

    from agent_host.api import create_app

    return TestClient(create_app(Path(__file__).resolve().parent.parent, llm, tmp_path / "h.db", tracker_env={},
                                 require_token=False, model_probe=lambda: {"name": llm.model, "ok": True}),
                      base_url="http://127.0.0.1:8765")


def test_choice_api(tmp_path):
    sw = SwitchLLM({"server": _server(), "gpt": _gpt()}, "server")
    c = _app(tmp_path, sw)
    h = {"X-Agent-Host": "1"}
    got = c.get("/model/choice", headers=h).json()
    assert got["choice"] == "server" and [o["id"] for o in got["options"]] == ["server", "gpt", "auto"]
    assert c.put("/model/choice", json={"choice": "gpt"}, headers=h).json()["choice"] == "gpt"
    assert sw.choice == "gpt"
    assert c.put("/model/choice", json={"choice": "x"}, headers=h).status_code == 422
    st = c.get("/status", headers=h).json()["model"]
    assert st["name"] == "gpt-5.6-luna" and st["choice"] == "gpt"


def test_choice_api_without_switch(tmp_path):
    c = _app(tmp_path, _gpt())
    h = {"X-Agent-Host": "1"}
    assert c.get("/model/choice", headers=h).json() == {"choice": None, "options": [], "used": None}
    assert c.put("/model/choice", json={"choice": "gpt"}, headers=h).status_code == 409


def test_main_builds_switch_and_logs_only_gpt_calls(tmp_path):
    """서버 모델은 게이트웨이가 기록하고, GPT 는 호스트가 보낸다(두 번 남지 않게)."""
    from agent_host.__main__ import llm_from_env
    from agent_host.call_log import RecordingLLM

    env = {"LLM_SERVER_BASE_URL": "http://127.0.0.1:8210/v1", "LLM_GPT_API_KEY": "sk-x", "LLM_DEFAULT": "auto",
           "CALL_LOG_URL": "http://127.0.0.1:8210"}
    llm, sender = llm_from_env(env, tmp_path / "host.db")
    assert isinstance(llm, SwitchLLM) and llm.choice == "auto" and sender is not None
    assert isinstance(llm.models["gpt"], RecordingLLM) and not isinstance(llm.models["server"], RecordingLLM)
    old, _ = llm_from_env({"OPENAI_API_KEY": "sk-x", "OPENAI_MODEL": "gpt-5.6-luna"}, tmp_path / "host.db")
    assert isinstance(old, OpenAILLM)             # 새 값이 없으면 예전 그대로
