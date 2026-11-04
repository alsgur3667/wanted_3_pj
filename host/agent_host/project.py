"""프로젝트 작업 공간: 매니저가 «어느 프로젝트에서 · 누구와 · 어느 채널에서» 말하는지 알게 한다.

- 매니저 지시문에 붙일 프로젝트 맥락을 만든다.
- 여러 사람이 같은 대화를 쓰므로, LLM에 보낼 때 사용자 말 앞에 «[이름]»을 붙인다.
- 도구(작업 보관소 직원)가 각 사람의 작업 도구와 채널에 쓸 수 있게 창구를 준다.

작업 도구(GitHub · Jira · Notion · Slack)는 프로젝트마다 사람마다 고른다. 개발자는 GitHub,
기획자는 Notion처럼 같은 프로젝트에서 서로 다른 도구를 쓸 수 있다.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

from agent_host import prompts
from agent_host.attachments import content_for_llm
from agent_host.store import Store
from agent_host.team import ROLES, TeamService
from agent_host.issue_format import custom_fields_line, merged_formats
from agent_host.trackers import KINDS, Http, TrackerError, make_tracker, urllib_http

LLM_KEYS = ("role", "content", "tool_calls", "tool_call_id")
MANAGER = "@매니저"


def mentions_manager(text: str) -> bool:
    return MANAGER in text


def member_label(account: dict) -> str:
    title = f" · {account['title']}" if account.get("title") else ""
    return f"{account['name']}({ROLES.get(account['role'], account['role'])}{title})"


def tracker_label(connection: dict) -> str:
    """구성원 한 명의 작업 도구 설명(팀 맥락 · LLM 이 읽는다). connection은 tracker · target 칸이 있는 dict.
    대상이 비었을 때 넣을 값 안내(TARGET_HINTS)는 화면에만 보인다 — 모든 호출에 붙는 잡음이었다(10/28 지시문 녹화)."""
    kind, target = connection.get("tracker") or "none", connection.get("target") or ""
    if kind == "none" or kind not in KINDS:
        return "연결 안 함"
    return f"{KINDS[kind]} {target}" if target else f"{KINDS[kind]}(연결 대상 없음)"


def _github_repos(project: dict) -> list[str]:
    """구성원이 고른 GitHub 저장소(대상이 있는 것), 이름순 · 중복 없이."""
    return sorted({m["target"] for m in project["members"] if m.get("tracker") == "github" and m.get("target")})


def _say(key: str, **values: str) -> str:
    return prompts.sentence("team_context", key, **values)   # 문장은 host/prompts/team_context/sentences.yaml


def project_prompt(project: dict, speaker: dict | None, conversation: dict, extra_guide: dict | None = None) -> str:
    lines = [
        _say("project_intro", name=project["name"]),
        _say("members", members=", ".join(member_label(m) for m in project["members"])),
    ]
    if speaker:
        lines.append(_say("speaker", speaker=member_label(speaker)))
    if conversation.get("kind") == "team":
        lines.append(_say("team_room"))
    elif conversation.get("channel"):
        lines.append(_say("channel", channel=conversation["channel"]))
    lines.append(_say("history"))
    lines.append(_say("trackers", trackers=", ".join(f"{m['name']} {tracker_label(m)}" for m in project["members"])))
    guide = [project["guide"].strip()] if project.get("guide", "").strip() else []
    guide += [f"{k}: {', '.join(map(str, v)) if isinstance(v, list) else v}" for k, v in (extra_guide or {}).items()]
    if guide:
        lines.append(_say("guide"))
        lines += [f"- {g}" for g in guide]
    return "\n".join(lines)


MEMBER_LINES = (_say("members", members=""), _say("trackers", trackers=""))   # 규칙 ⑤ 로 빼는 두 줄의 앞머리


def without_members(text: str) -> str:
    """팀 맥락에서 팀원 이름이 든 두 줄(구성원 · 사람마다 작업 도구)을 뺀다. 말한 사람 · 지금 있는 곳 · 팀 지침은 남긴다.
    서버 모델이 통역 답에 조회 결과에 없는 담당(«현우(개발자)가 작업해야»)을 이 목록에서 골라 붙였다(10/28, 3번에 5건)."""
    return "\n".join(line for line in text.split("\n") if not line.startswith(MEMBER_LINES))


class Workspace:
    def __init__(self, store: Store, teams: TeamService | None = None, env: Mapping[str, str] = os.environ,
                 http: Http = urllib_http, embedder=None):
        self.store, self.teams, self.env, self.http = store, teams, env, http
        self.embedder = embedder   # 비슷한 이슈 찾기에 쓰는 임베딩 연결(embed.py). 없으면 낱말 겹침만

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
        text = project_prompt(project, speaker, conversation, self._team_guide(project))
        line = custom_fields_line(self.issue_formats(project))
        return f"{text}\n{line}" if line else text

    def _team(self, project: dict):
        """구성원이 고른 GitHub 저장소의 .agency/team.yaml(없거나 못 읽으면 None)."""
        repos = _github_repos(project)
        if self.teams is None or not repos:
            return None
        team, _, _ = self.teams.team(repos[0])
        return team

    def schedule_tracker(self, project: dict):
        """홈 일정 패널이 읽고 쓰는 GitHub 저장소: 구성원이 고른 저장소 중 이름순 첫 번째. 없으면 None, 토큰이 없으면 TrackerError."""
        repos = _github_repos(project)
        if not repos:
            return None
        return make_tracker("github", repos[0], self.env, self.http, self.embedder)

    def issue_formats(self, project: dict) -> dict[str, str]:
        """이슈 본문 형식: 앱의 프로젝트 설정 > 저장소 .agency/team.yaml > 기본값(issue_format.py)."""
        project = self.store.get_project(project["id"]) or project   # 대화가 열린 뒤 설정을 바꿨을 수 있다
        team = self._team(project)
        return merged_formats(project.get("issue_format"), team.issue_format if team else None)

    def _team_guide(self, project: dict) -> dict:
        """구성원이 고른 GitHub 저장소에 .agency/team.yaml이 있으면 팀 지침만 덧붙인다(없으면 그냥 넘어간다)."""
        team = self._team(project)
        return team.guide if team else {}

    def for_llm(self, messages: list[dict]) -> list[dict]:
        names = {a["id"]: a["name"] for a in self.store.list_accounts()}
        out = []
        for m in messages:
            if m.get("role") in ("route", "turn_log"):  # 경로 · 처리 기록은 LLM에 보내지 않는다
                continue
            clean = {k: v for k, v in m.items() if k in LLM_KEYS}
            clean["content"] = content_for_llm(m)
            if m.get("role") == "user" and m.get("author"):
                clean["content"] = f"[{names.get(m['author'], m['author'])}] {clean['content']}"
            out.append(clean)
        return out

    # --- 도구(작업 보관소 직원)가 쓰는 것 ---

    def connection(self, project: dict, account_id: str | None) -> dict:
        return next((m for m in project["members"] if m["id"] == account_id), {"tracker": "none", "target": ""})

    def tracker(self, project: dict, account_id: str | None):
        """이 사람이 이 프로젝트에서 고른 작업 도구. 쓸 수 없으면 TrackerError."""
        member = self.connection(project, account_id)
        try:
            return make_tracker(member["tracker"], member["target"], self.env, self.http, self.embedder)
        except TrackerError as e:
            who = member.get("name") or "나"
            raise TrackerError(f"{who}의 작업 도구: {e}") from e

    def issue_owner(self, project: dict, account_id: str | None) -> dict | None:
        """비개발자의 이슈가 생기는 개발자(구성원). 말한 사람이 비개발자이고, 도구를 고른 개발자 중 도구가 다른 첫 사람.
        없으면 None — 이슈도 조회도 말한 사람의 도구에서 한다(10/29 #157, 10/30 조회도 같은 규칙)."""
        account = self.store.get_account(account_id) if account_id else None
        if not account or account.get("role") != "non_dev":
            return None
        mine = self.connection(project, account_id)
        return next((m for m in project["members"] if m.get("role") == "dev" and m.get("tracker", "none") != "none"
                     and (m["tracker"], m["target"]) != (mine.get("tracker"), mine.get("target"))), None)

    def lookup_tracker(self, project: dict, account_id: str | None):
        """진행 조회 · 찾기를 할 도구: 이슈가 있는 곳(issue_owner 의 도구), 없으면 말한 사람의 도구. 쓸 수 없으면 TrackerError."""
        owner = self.issue_owner(project, account_id)
        return self.tracker(project, owner["id"] if owner else account_id)

    def team_trackers(self, project: dict) -> list[tuple[dict, object]]:
        """구성원들이 고른 작업 도구(같은 도구 · 대상은 한 번만). (구성원, 도구 또는 TrackerError).
        도구만 고르고 연결 대상을 비워 둔 사람은 아직 연결하지 않은 것으로 보고 뺀다 — 남길 때마다 «남기지 못함»이
        떠서 시연이 끊겼다(11/02, 서연의 Slack). 토큰이 없는 것처럼 설정이 틀린 것은 그대로 TrackerError 로 알린다."""
        seen, out = set(), []
        for m in project["members"]:
            key = (m.get("tracker"), m.get("target"))
            if m.get("tracker", "none") == "none" or not (m.get("target") or "").strip() or key in seen:
                continue
            seen.add(key)
            try:
                out.append((m, make_tracker(m["tracker"], m["target"], self.env, self.http, self.embedder)))
            except TrackerError as e:
                out.append((m, e))
        return out

    def post_to_channel(self, project_id: str, channel: str, text: str, by: str | None = None) -> dict:
        """채널에 매니저 이름으로 글을 남긴다. 채널이 없으면 만든다."""
        found = self.store.find_channel(project_id, channel) or self.store.create_channel(project_id, channel, "non_dev")
        message = {"role": "assistant", "content": text}
        if by:
            message["report_by"] = by
        self.store.add_message(found["id"], message)
        return found


def restore_team_project(store: Store, teams: TeamService, preset_id: str = "non_dev") -> dict | None:
    """10/22에 설정 화면에서 연결한 팀 저장소(.agency/team.yaml)를 프로젝트로 살린다(한 번만).
    팀원은 계정으로 더하고, 모두의 작업 도구를 그 GitHub 저장소로 둔다. 읽지 못하면 다음에 다시 해 본다."""
    repo = store.get_config("team_repo")
    if not repo or store.get_config("team_restored"):
        return None
    team, _, _ = teams.team(repo)
    if team is None:
        return None
    for m in team.members:
        store.add_account(m.id, m.name, m.role)
    ids = [m.id for m in team.members]
    project = store.find_project(team.name) or store.create_project(team.name, "", ids, preset_id)
    for account_id in ids:
        store.set_connection(project["id"], account_id, "github", repo)
    store.set_config("team_restored", "1")
    return store.get_project(project["id"])
