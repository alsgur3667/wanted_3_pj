"""직군 프리셋: 시스템 프롬프트, 쓸 에이전트, 설정 기본값."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass, field
from pathlib import Path

import yaml

DEFAULT_PRESET = "non_dev"


@dataclass(frozen=True)
class Preset:
    id: str
    name: str
    system_prompt: str
    agents: list[str]
    settings: dict[str, dict] = field(default_factory=dict)


def load_presets(presets_dir: Path, known_agents: Collection[str]) -> dict[str, Preset]:
    presets = {}
    for path in sorted(Path(presets_dir).glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        presets[data["id"]] = Preset(
            id=data["id"],
            name=data["name"],
            system_prompt=data.get("system_prompt", ""),
            # 설치되지 않은 에이전트를 가리키는 프리셋도 나머지는 쓸 수 있어야 한다
            agents=[a for a in data.get("agents", []) if a in known_agents],
            settings=data.get("settings") or {},
        )
    return presets
