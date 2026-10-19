"""에이전트 폴더 자동 등록."""

from __future__ import annotations

from pathlib import Path
from textwrap import dedent

from agent_host.registry import load_agents

ECHO = dedent(
    """
    from agent_host.spec import Agent, ToolContext, tool

    @tool
    def say(ctx: ToolContext, text: str) -> dict:
        \"\"\"따라 말한다.\"\"\"
        return {"summary": text, "table": None}

    AGENT = Agent(id="{id}", name="에코", description="", settings=[], tools=[say])
    """
)


def write_agent(root: Path, folder: str, source: str) -> None:
    (root / folder).mkdir(parents=True)
    (root / folder / "agent.py").write_text(source, encoding="utf-8")


def test_폴더의_agent_py를_등록한다(tmp_path):
    write_agent(tmp_path, "echo", ECHO.replace("{id}", "echo"))
    reg = load_agents(tmp_path)
    assert list(reg.agents) == ["echo"] and reg.failures == {}


def test_import_오류인_에이전트만_빠진다(tmp_path):
    write_agent(tmp_path, "good", ECHO.replace("{id}", "good"))
    write_agent(tmp_path, "broken", 'raise RuntimeError("boom")')
    reg = load_agents(tmp_path)
    assert list(reg.agents) == ["good"]
    assert "boom" in reg.failures["broken"]


def test_AGENT_없음과_id_불일치는_실패로_기록(tmp_path):
    write_agent(tmp_path, "noagent", "x = 1")
    write_agent(tmp_path, "wrongid", ECHO.replace("{id}", "other"))
    reg = load_agents(tmp_path)
    assert reg.agents == {}
    assert set(reg.failures) == {"noagent", "wrongid"}


def test_밑줄로_시작하는_폴더는_건너뛴다(tmp_path):
    write_agent(tmp_path, "__pycache__", "raise RuntimeError")
    assert load_agents(tmp_path).failures == {}


def test_전체_도구_이름을_해석한다(tmp_path):
    write_agent(tmp_path, "echo", ECHO.replace("{id}", "echo"))
    reg = load_agents(tmp_path)
    agent, spec = reg.find_tool("echo__say")
    assert agent.id == "echo" and spec.name == "say"
    assert reg.find_tool("echo__nope") is None
    assert reg.find_tool("garbage") is None
    assert reg.find_tool("ghost__say") is None
