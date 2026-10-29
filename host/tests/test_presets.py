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


def test_실제_프리셋은_개발자와_비개발자_두_개다():
    presets = load_presets(HOST / "prompts" / "presets", known_agents={"fileflow"})
    assert set(presets) == {"dev", "non_dev"}
    assert {p.name for p in presets.values()} == {"개발자", "비개발자"}
    assert DEFAULT_PRESET in presets
    assert all(p.agents == ["fileflow"] for p in presets.values())
    assert all(p.system_prompt.strip() for p in presets.values())


def test_비개발자_말투에_개발_용어_바꿔_쓰기가_있다():
    text = load_presets(HOST / "prompts" / "presets", known_agents={"fileflow", "tracker"})["non_dev"].system_prompt
    assert "PR" in text and "코드 변경" in text and "검토 기다림" in text


def test_비개발자에게는_이슈_대신_등록한_문제로_말한다():
    """10/29 민혁: «이슈»는 개발자에게는 편하지만 비개발자가 받아들이기 어렵다(«전에도 이런 문제 있었어?»에 «이슈»를 반복)."""
    text = load_presets(HOST / "prompts" / "presets", known_agents={"fileflow", "tracker"})["non_dev"].system_prompt
    assert "이슈 → 등록한 문제" in text and "등록한 문제 #" in text
