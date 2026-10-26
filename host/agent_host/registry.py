"""`agents/<id>/agent.py`를 훑어 에이전트를 등록한다.

에이전트 하나가 깨져도 호스트는 뜬다. 깨진 에이전트와 이유는 `failures`에 남겨
설정 화면에서 보여준다.
"""

from __future__ import annotations

import importlib.util
from dataclasses import dataclass, field
from pathlib import Path

from agent_host.spec import Agent, ToolSpec

SEPARATOR = "__"


@dataclass
class Registry:
    agents: dict[str, Agent] = field(default_factory=dict)
    failures: dict[str, str] = field(default_factory=dict)

    def find_tool(self, full_name: str) -> tuple[Agent, ToolSpec] | None:
        agent_id, sep, tool_name = full_name.partition(SEPARATOR)
        agent = self.agents.get(agent_id)
        if not sep or agent is None:
            return None
        for spec in agent.tool_specs():
            if spec.name == tool_name:
                return agent, spec
        return None


def load_agents(agents_dir: Path, only: set[str] | None = None) -> Registry:
    """only 를 주면 그 이름의 직원만 켠다(서버 호스트는 PC 파일을 다루는 직원을 켜지 않는다)."""
    registry = Registry()
    for folder in sorted(p for p in Path(agents_dir).iterdir() if p.is_dir()):
        if folder.name.startswith("_") or not (folder / "agent.py").is_file():
            continue
        if only is not None and folder.name not in only:
            continue
        try:
            registry.agents[folder.name] = _load(folder)
        except Exception as e:  # 어떤 오류든 그 에이전트만 뺀다
            registry.failures[folder.name] = f"{type(e).__name__}: {e}"
    return registry


def _load(folder: Path) -> Agent:
    spec = importlib.util.spec_from_file_location(f"agents_{folder.name}", folder / "agent.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    agent = getattr(module, "AGENT", None)
    if not isinstance(agent, Agent):
        raise TypeError("agent.py에 AGENT = Agent(...)가 없다")
    if agent.id != folder.name:
        raise ValueError(f"AGENT.id({agent.id})가 폴더 이름({folder.name})과 다르다")
    agent.tool_specs()  # @tool 누락을 여기서 잡는다
    return agent
