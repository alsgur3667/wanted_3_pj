"""프로젝트 작업 공간: 매니저가 «어느 프로젝트에서 · 누구와 · 어느 채널에서» 말하는지 알게 한다.

- 매니저 지시문에 붙일 프로젝트 맥락을 만든다.
- 여러 사람이 같은 대화를 쓰므로, LLM에 보낼 때 사용자 말 앞에 «[이름]»을 붙인다.
- 도구(작업 보관소 직원)가 보관소와 채널에 쓸 수 있게 창구를 준다.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

from agent_host.store import Store
from agent_host.team import ROLES, TeamService
from agent_host.trackers import KINDS, TARGET_HINTS, Http, make_tracker, urllib_http

LLM_KEYS = ("role", "content", "tool_calls", "tool_call_id")
MANAGER = "@매니저"


def mentions_manager(text: str) -> bool:
    return MANAGER in text


def member_label(account: dict) -> str:
    title = f" · {account['title']}" if account.get("title") else ""
    return f"{account['name']}({ROLES.get(account['role'], account['role'])}{title})"


def tracker_label(project: dict) -> str:
    kind, target = project["tracker"], project["target"]
    if kind == "none":
        return "연결 안 함"
    return f"{KINDS[kind]} {target}" if target else f"{KINDS[kind]}(대상 미설정: {TARGET_HINTS[kind]})"


def project_prompt(project: dict, speaker: dict | None, conversation: dict, extra_guide: dict | None = None) -> str:
    lines = [
        f"당신은 «{project['name']}» 프로젝트에 붙은 전담 매니저다. 일을 정리하고 전하지만, 결정은 사람이 한다.",
        "구성원: " + ", ".join(member_label(m) for m in project["members"]),
    ]
    if speaker:
        lines.append(f"지금 말하는 사람: {member_label(speaker)}. 이 사람의 직군에 맞는 말로 답한다.")
    if conversation.get("kind") == "team":
        lines.append("지금 있는 곳: 팀 채팅(팀원끼리 대화하는 방). 누군가 @매니저로 불렀으니 그 부탁에만 짧게 답한다.")
    elif conversation.get("channel"):
        lines.append(f"지금 있는 곳: #{conversation['channel']} 채널")
    lines.append("대화 기록에서 «[이름] 말»은 그 사람이 한 말이다.")
    lines.append(f"작업 보관소: {tracker_label(project)}")
    guide = [project["guide"].strip()] if project.get("guide", "").strip() else []
    guide += [f"{k}: {', '.join(map(str, v)) if isinstance(v, list) else v}" for k, v in (extra_guide or {}).items()]
    if guide:
        lines.append("팀 지침:")
        lines += [f"- {g}" for g in guide]
    return "\n".join(lines)


class Workspace:
    def __init__(self, store: Store, teams: TeamService | None = None, env: Mapping[str, str] = os.environ,
                 http: Http = urllib_http):
        self.store, self.teams, self.env, self.http = store, teams, env, http

    # --- 오케스트레이터가 쓰는 것 ---

    def project_of(self, conversation: dict | None) -> dict | None:
        if not conversation or not conversation.get("project_id"):
            return None
        return self.store.get_project(conversation["project_id"])

    def prompt(self, conversation: dict | None, author: str | None) -> str:
        project = self.project_of(conversation)
        if project is None:
            return ""
        speaker = self.store.get_account(author) if author else None
        return project_prompt(project, speaker, conversation, self._team_guide(project))

    def _team_guide(self, project: dict) -> dict:
        """GitHub 프로젝트의 저장소에 .agency/team.yaml이 있으면 팀 지침만 덧붙인다(없으면 그냥 넘어간다)."""
        if self.teams is None or project["tracker"] != "github" or not project["target"]:
            return {}
        team, _, _ = self.teams.team(project["target"])
        return team.guide if team else {}

    def for_llm(self, messages: list[dict]) -> list[dict]:
        names = {a["id"]: a["name"] for a in self.store.list_accounts()}
        out = []
        for m in messages:
            clean = {k: v for k, v in m.items() if k in LLM_KEYS}
            if m.get("role") == "user" and m.get("author"):
                clean["content"] = f"[{names.get(m['author'], m['author'])}] {m['content']}"
            out.append(clean)
        return out

    # --- 도구(작업 보관소 직원)가 쓰는 것 ---

    def tracker(self, project: dict):
        return make_tracker(project["tracker"], project["target"], self.env, self.http)

    def post_to_channel(self, project_id: str, channel: str, text: str, by: str | None = None) -> dict:
        """채널에 매니저 이름으로 글을 남긴다. 채널이 없으면 만든다."""
        found = self.store.find_channel(project_id, channel) or self.store.create_channel(project_id, channel, "non_dev")
        message = {"role": "assistant", "content": text}
        if by:
            message["report_by"] = by
        self.store.add_message(found["id"], message)
        return found
