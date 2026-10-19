"""직군 프리셋."""

from __future__ import annotations

from pathlib import Path

from agent_host.presets import DEFAULT_PRESET, load_presets

HOST = Path(__file__).resolve().parent.parent


def test_프리셋을_읽고_모르는_에이전트는_뺀다(tmp_path):
    (tmp_path / "developer.yaml").write_text(
        "id: developer\nname: 개발자\nsystem_prompt: 짧게\nagents: [fileflow, ghost]\n",
        encoding="utf-8",
    )
    presets = load_presets(tmp_path, known_agents={"fileflow"})
    assert presets["developer"].agents == ["fileflow"]
    assert presets["developer"].settings == {}


def test_실제_프리셋_3개가_있다():
    presets = load_presets(HOST / "presets", known_agents={"fileflow"})
    assert set(presets) == {"general", "developer", "office"}
    assert DEFAULT_PRESET in presets
    assert all(p.agents == ["fileflow"] for p in presets.values())
    assert all(p.system_prompt.strip() for p in presets.values())
