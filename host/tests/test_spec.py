"""에이전트 규격: 함수에서 도구 스키마를 만든다."""

from __future__ import annotations

from typing import Literal

import pytest
from pydantic import ValidationError

from agent_host.spec import Agent, ToolContext, tool


def test_타입_힌트와_docstring으로_스키마를_만든다():
    @tool
    def find(ctx: ToolContext, query: str, limit: int = 20) -> dict:
        """파일을 찾는다."""

    s = find.__tool_spec__
    assert s.name == "find" and s.description == "파일을 찾는다."
    assert s.parameters["type"] == "object"
    assert set(s.parameters["properties"]) == {"query", "limit"}
    assert s.parameters["required"] == ["query"]
    assert s.requires_approval is False


def test_Literal은_enum이_된다():
    @tool
    def f(ctx: ToolContext, kind: Literal["Images", "Audio"]) -> dict:
        """."""

    assert f.__tool_spec__.parameters["properties"]["kind"]["enum"] == ["Images", "Audio"]


def test_승인_필요_도구는_표시가_붙는다():
    def pv(ctx, plan_id):
        return {"summary": "x", "table": None}

    @tool(requires_approval=True, preview=pv)
    def apply(ctx: ToolContext, plan_id: str) -> dict:
        """."""

    assert apply.__tool_spec__.requires_approval and apply.__tool_spec__.preview is pv


def test_args_model이_잘못된_인자를_거부한다():
    @tool
    def f(ctx: ToolContext, limit: int) -> dict:
        """."""

    with pytest.raises(ValidationError):
        f.__tool_spec__.args_model(limit="많이")


def test_리스트_기본값은_호출마다_새로_만든다():
    @tool
    def f(ctx: ToolContext, exclude: list[str] = []) -> dict:  # noqa: B006
        """."""

    model = f.__tool_spec__.args_model
    a, b = model(), model()
    a.exclude.append("x")
    assert b.exclude == []
    assert "exclude" not in f.__tool_spec__.parameters.get("required", [])


def test_데코레이터_없는_함수는_Agent_tool_specs에서_오류():
    def bare(ctx):
        ...

    with pytest.raises(TypeError):
        Agent(id="a", name="A", description="", settings=[], tools=[bare]).tool_specs()
