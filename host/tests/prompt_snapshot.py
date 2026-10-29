"""지시문 · 코드 규칙 값을 한 dict 로 모은다. host/prompts/ 로 옮기기 전과 뒤가 글자까지 같은지 보는 데 쓴다.

python -m tests.prompt_snapshot 으로 tests/fixtures/prompts_snapshot.json 을 다시 만든다(지시문을 일부러 고쳤을 때만).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

FIXTURE = Path(__file__).parent / "fixtures" / "prompts_snapshot.json"


def _re(p: re.Pattern) -> list:
    return [p.pattern, p.flags & ~re.UNICODE]


def snapshot() -> dict:
    from agent_host import flow, orchestrator, project, team, transcribe
    from agent_host.presets import load_presets

    host = Path(flow.__file__).parent.parent
    presets_dir = host / "prompts" / "presets" if (host / "prompts" / "presets").is_dir() else host / "presets"
    presets = load_presets(presets_dir, known_agents={"fileflow", "tracker"})
    members = [
        {"name": "지수", "role": "non_dev", "title": "기획", "tracker": "notion", "target": "db1"},
        {"name": "현우", "role": "dev", "tracker": "github", "target": "a/b"},
    ]
    proj = {"name": "쇼핑앱", "members": members, "guide": "이슈는 한국어로"}
    t = team.Team(name="쇼핑앱",
                  members=(team.Member(id="u1", name="지수", role="non_dev"), team.Member(id="u2", name="현우", role="dev")),
                  guide={"말투": "짧게", "용어": ["PR", "배포"]})
    return {
        "classify": flow.CLASSIFY_PROMPT,
        "missing": flow.MISSING_PROMPT,
        "common": flow.COMMON,
        "nodes": {k: {"name": n.name, "prompt": n.prompt, "tools": list(n.tools), "version": n.version}
                  for k, n in flow.NODES.items()},
        "intents": flow.INTENTS,
        "ask_below": flow.ASK_BELOW,
        "fields": flow.FIELDS,
        "questions": flow.QUESTIONS,
        "essential": {k: list(v) for k, v in flow.ESSENTIAL.items()},
        "ask_at_most": flow.ASK_AT_MOST,
        "ask_order": list(flow.ASK_ORDER),
        "earlier": flow.EARLIER,
        "seen": {k: _re(v) for k, v in flow._SEEN.items()},
        "pointing": _re(flow._POINTING),
        "list": _re(flow._LIST),
        "write": _re(flow._WRITE),
        "when": _re(flow._WHEN),
        "dated": _re(flow._DATED),
        "date_note": flow.DATE_NOTE,
        "memo_first_turn": orchestrator.MEMO_FIRST_TURN,
        "memo_write_tools": sorted(orchestrator.MEMO_WRITE_TOOLS),
        "no_member_nodes": sorted(orchestrator.NO_MEMBER_NODES),   # 들어 있는지만 본다(순서 무관)
        "must_lookup_nodes": sorted(orchestrator.MUST_LOOKUP_NODES),
        "member_lines": list(project.MEMBER_LINES),
        "project_prompt": [
            project.project_prompt(proj, members[0], {"kind": "team"}, {"형식": ["버그", "기능"]}),
            project.project_prompt({**proj, "guide": ""}, None, {"channel": "요청"}),
        ],
        "team_prompt": [team.team_prompt(t, "u2"), team.team_prompt(t, "")],
        "presets": {k: p.system_prompt for k, p in presets.items()},
        "stt_prompt": transcribe.stt_prompt(["지수", "현우"]),
    }


if __name__ == "__main__":
    FIXTURE.parent.mkdir(exist_ok=True)
    FIXTURE.write_text(json.dumps(snapshot(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(FIXTURE)
