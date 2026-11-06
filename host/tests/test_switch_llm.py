"""모델 전환(서버 · GPT · 자동) — 기본은 서버, 서버가 안 되면 GPT(PRD REQ-07, 11/02)."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from agent_host.cli_llm import CliLLM, cli_from_env
from agent_host.llm import FakeLLM, LLMError, OpenAILLM, SwitchLLM, TurnEnd, models_from_env
from agent_host.status import probe_model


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


# ---------- 내 PC CLI(11/05, 설계 7-2) ----------

class _Cli(FakeLLM):
    """CliLLM 의 이름 · 별칭만 흉내 낸 대역."""

    where = "내 PC"
    base_url = None
    api_key = None

    def __init__(self, alias="haiku"):
        super().__init__([TurnEnd("CLI 답", [])] * 3)
        self.alias = alias

    @property
    def model(self):
        return f"claude-cli/{self.alias}"

    def set_alias(self, alias):
        if alias not in ("haiku", "sonnet", "opus"):
            raise ValueError(alias)
        self.alias = alias


def _found(_):
    return "C:/x/claude.exe"


def test_cli는_찾으면_켜고_서버_호스트와_끔_설정에서는_끈다():
    assert cli_from_env({}, which=_found).model == "claude-cli/sonnet"
    assert cli_from_env({"LLM_CLI_MODEL": "haiku"}, which=_found).model == "claude-cli/haiku"
    assert cli_from_env({"LLM_CLI": "off"}, which=_found) is None
    assert cli_from_env({"AGENT_HOST_BIND": "0.0.0.0"}, which=_found) is None
    assert cli_from_env({"AGENT_HOST_BIND": "127.0.0.1"}, which=_found) is not None
    assert cli_from_env({}, which=lambda _: None) is None


def test_LLM_CLI_MODEL이_목록_밖이면_시작할_때_알린다():
    with pytest.raises(ValueError):
        cli_from_env({"LLM_CLI_MODEL": "gpt"}, which=_found)


def test_키가_없어도_cli가_있으면_모델_목록이_생긴다(monkeypatch):
    monkeypatch.setattr(CliLLM, "logged_in", lambda self: True)
    models, choice = models_from_env({}, which=_found)
    assert list(models) == ["cli"] and choice == "cli"


def test_which를_주지_않으면_cli를_찾지_않는다():
    assert models_from_env({"OPENAI_MODEL": "gpt-5.6-luna"}) is None


def test_기본값은_LLM_DEFAULT가_먼저고_다음이_로그인된_cli다(monkeypatch):
    monkeypatch.setattr(CliLLM, "logged_in", lambda self: True)
    env = {"LLM_SERVER_BASE_URL": "http://x/v1"}
    assert models_from_env(env, which=_found)[1] == "cli"
    assert models_from_env({**env, "LLM_DEFAULT": "server"}, which=_found)[1] == "server"
    monkeypatch.setattr(CliLLM, "logged_in", lambda self: False)
    assert models_from_env(env, which=_found)[1] == "server"


def test_자동_순서는_cli_서버_gpt다():
    cli, server = Down(), Down()
    sw = SwitchLLM({"gpt": _gpt(), "server": server, "cli": cli}, "auto")
    assert _drain(sw)[-1].text == "GPT 답" and sw.used == "gpt"
    assert cli.calls == 1 and server.calls == 1


def test_자동은_두_모델부터_고를_수_있다():
    assert "auto" not in [o["id"] for o in SwitchLLM({"cli": _Cli()}, "cli").options()]
    assert "auto" in [o["id"] for o in SwitchLLM({"cli": _Cli(), "gpt": _gpt()}, "cli").options()]


def test_cli_옵션은_내_PC로_표시한다():
    option = SwitchLLM({"cli": _Cli()}, "cli").options()[0]
    assert option["where"] == "내 PC" and option["label"] == "내 Claude CLI" and option["model"] == "claude-cli/haiku"


def test_상태는_probe가_있으면_그것을_쓴다():
    class Probing:
        def probe(self):
            return {"name": "c", "where": "내 PC", "ok": True, "message": "로그인됨"}

    assert probe_model(Probing())["where"] == "내 PC"


def test_스위치도_고른_모델의_probe를_쓴다():
    cli = _Cli()
    cli.probe = lambda: {"name": cli.model, "where": "내 PC", "ok": False, "message": "로그인 필요"}
    assert probe_model(SwitchLLM({"cli": cli}, "cli"))["message"] == "로그인 필요"


def _app_env(tmp_path, llm, env=None):
    from pathlib import Path

    from agent_host.api import create_app

    return TestClient(create_app(Path(__file__).resolve().parent.parent, llm, tmp_path / "h.db", tracker_env=env or {},
                                 require_token=False, model_probe=lambda: {"name": "x", "ok": True}),
                      base_url="http://127.0.0.1:8765")


H = {"X-Agent-Host": "1"}


def test_고른_모델을_저장해_다음_시작에_쓴다(tmp_path):
    _app_env(tmp_path, SwitchLLM({"server": _server(), "gpt": _gpt()}, "server")).put(
        "/model/choice", json={"choice": "gpt"}, headers=H)
    again = SwitchLLM({"server": _server(), "gpt": _gpt()}, "server")
    _app_env(tmp_path, again)
    assert again.choice == "gpt"


def test_LLM_FORCE만_저장값보다_앞선다(tmp_path):
    _app_env(tmp_path, SwitchLLM({"server": _server(), "gpt": _gpt()}, "server")).put(
        "/model/choice", json={"choice": "gpt"}, headers=H)
    forced = SwitchLLM({"server": _server(), "gpt": _gpt()}, "server")
    _app_env(tmp_path, forced, {"LLM_FORCE": "server"})
    assert forced.choice == "server"


def test_env의_LLM_DEFAULT는_저장값을_덮지_않는다(tmp_path):
    _app_env(tmp_path, SwitchLLM({"server": _server(), "gpt": _gpt()}, "server")).put(
        "/model/choice", json={"choice": "gpt"}, headers=H)
    again = SwitchLLM({"server": _server(), "gpt": _gpt()}, "server")
    _app_env(tmp_path, again, {"LLM_DEFAULT": "server"})
    assert again.choice == "gpt"


def test_시작_값은_LLM_FORCE가_LLM_DEFAULT보다_앞선다():
    env = {"LLM_SERVER_BASE_URL": "http://x/v1", "LLM_GPT_API_KEY": "k", "LLM_DEFAULT": "server", "LLM_FORCE": "gpt"}
    assert models_from_env(env)[1] == "gpt"


def test_OPENAI_한_벌은_cli가_있어도_쓸_수_있고_기본값이다(monkeypatch):
    monkeypatch.setattr(CliLLM, "logged_in", lambda self: False)
    models, choice = models_from_env({"OPENAI_API_KEY": "k", "OPENAI_MODEL": "m"}, which=_found)
    assert set(models) == {"cli", "gpt"} and choice == "gpt" and models["gpt"].model == "m"
    models, choice = models_from_env({"OPENAI_API_KEY": "k", "OPENAI_MODEL": "m", "OPENAI_BASE_URL": "http://x/v1"}, which=_found)
    assert set(models) == {"cli", "server"} and choice == "server" and models["server"].base_url == "http://x/v1"


def test_LLM_설정이_있으면_OPENAI_한_벌은_더하지_않는다():
    models, _ = models_from_env({"LLM_GPT_API_KEY": "k", "OPENAI_API_KEY": "o", "OPENAI_MODEL": "m"}, which=_found)
    assert set(models) == {"cli", "gpt"} and models["gpt"].api_key == "k"


def test_저장값이_지금_없는_모델이면_무시하고_켠다(tmp_path):
    _app_env(tmp_path, SwitchLLM({"server": _server(), "gpt": _gpt()}, "server")).put(
        "/model/choice", json={"choice": "gpt"}, headers=H)
    again = SwitchLLM({"server": _server()}, "server")
    _app_env(tmp_path, again)
    assert again.choice == "server"


def test_CLI_모델을_앱에서_바꾸고_저장한다(tmp_path):
    from agent_host.call_log import RecordingLLM

    cli = _Cli()
    c = _app_env(tmp_path, SwitchLLM({"cli": RecordingLLM(cli, lambda row: None, "t")}, "cli"))
    got = c.get("/model/cli", headers=H).json()
    assert got == {"available": True, "alias": "haiku", "options": ["haiku", "sonnet", "opus"]}
    assert c.put("/model/cli", json={"alias": "sonnet"}, headers=H).json()["alias"] == "sonnet"
    assert cli.model == "claude-cli/sonnet"
    assert c.put("/model/cli", json={"alias": "gpt"}, headers=H).status_code == 422
    next_cli = _Cli()
    _app_env(tmp_path, SwitchLLM({"cli": next_cli}, "cli"))
    assert next_cli.model == "claude-cli/sonnet"


def test_CLI가_없는_호스트의_CLI_모델_API(tmp_path):
    c = _app_env(tmp_path, SwitchLLM({"gpt": _gpt()}, "gpt"))
    assert c.get("/model/cli", headers=H).json()["available"] is False
    assert c.put("/model/cli", json={"alias": "sonnet"}, headers=H).status_code == 409
