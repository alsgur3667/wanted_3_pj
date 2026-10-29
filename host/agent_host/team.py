"""팀 프로필: 팀 저장소의 `.agency/team.yaml`을 읽어 매니저에게 팀 맥락을 준다.

팀 파일은 저장소에 두고 PR로 고친다. 두 사람의 앱이 같은 팀원 · 지침을 본다.
읽기는 GitHub API로 하고(비공개 저장소라 토큰이 필요하다), 5분 동안 캐시한다.
읽기에 실패하면 마지막으로 읽은 내용을 쓰고 경고를 붙인다.
"""

from __future__ import annotations

import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

import yaml

from agent_host import prompts

TEAM_PATH = ".agency/team.yaml"
ROLES = {"dev": "개발자", "non_dev": "비개발자"}
CACHE_SECONDS = 300


class TeamError(Exception):
    """팀 파일을 읽거나 검사하지 못했다. 메시지는 사용자에게 그대로 보인다."""


@dataclass(frozen=True)
class Member:
    id: str
    name: str
    role: str

    def label(self) -> str:
        return f"{self.name}({ROLES[self.role]})"

    def as_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "role": self.role}


@dataclass(frozen=True)
class Team:
    name: str
    members: tuple[Member, ...]
    guide: dict = field(default_factory=dict)
    issue_format: dict = field(default_factory=dict)   # 종류(bug · feature · design) → 이슈 본문 형식(issue_format.py)

    def member(self, member_id: str) -> Member | None:
        return next((m for m in self.members if m.id == member_id), None)

    def as_dict(self) -> dict:
        return {"name": self.name, "members": [m.as_dict() for m in self.members], "guide": self.guide}


def parse_team(text: str) -> Team:
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise TeamError(f"team.yaml의 YAML 문법이 틀렸다: {e}") from e
    if not isinstance(data, dict):
        raise TeamError("team.yaml 형식이 아니다: 맨 위는 team · members · guide 항목이어야 한다")
    name = data.get("team")
    if not isinstance(name, str) or not name.strip():
        raise TeamError("team.yaml에 team(팀 이름)이 없다")
    raw_members = data.get("members")
    if not isinstance(raw_members, list) or not raw_members:
        raise TeamError("team.yaml에 팀원(members)이 한 명 이상 있어야 한다")
    members, seen = [], set()
    for i, m in enumerate(raw_members, 1):
        if not isinstance(m, dict) or not m.get("id") or not m.get("name"):
            raise TeamError(f"팀원 {i}번째에 id · name이 없다")
        if m.get("role") not in ROLES:
            raise TeamError(f"팀원 {m['name']}의 직군(role)은 dev 또는 non_dev여야 한다: {m.get('role')}")
        if m["id"] in seen:
            raise TeamError(f"팀원 id가 중복이다: {m['id']}")
        seen.add(m["id"])
        members.append(Member(str(m["id"]), str(m["name"]), m["role"]))
    guide = data.get("guide") or {}
    if not isinstance(guide, dict):
        raise TeamError("team.yaml의 guide(팀 지침)는 항목: 값 형식이어야 한다")
    issue_format = data.get("issue_format") or {}
    if not isinstance(issue_format, dict) or not all(isinstance(v, str) for v in issue_format.values()):
        raise TeamError("team.yaml의 issue_format(이슈 본문 형식)은 종류: 형식 글 모양이어야 한다(예: bug: |)")
    return Team(name.strip(), tuple(members), guide, {str(k): v for k, v in issue_format.items()})


def team_prompt(team: Team, me_id: str) -> str:
    """매니저 지시문에 붙이는 팀 맥락. 문장은 host/prompts/team_context/sentences.yaml."""
    lines = [
        prompts.sentence("team_context", "team_intro", name=team.name),
        prompts.sentence("team_context", "team_members", members=", ".join(m.label() for m in team.members)),
    ]
    me = team.member(me_id) if me_id else None
    if me:
        lines.append(prompts.sentence("team_context", "speaker", speaker=me.label()))
    if team.guide:
        lines.append(prompts.sentence("team_context", "guide"))
        lines += [f"- {k}: {', '.join(map(str, v)) if isinstance(v, list) else v}" for k, v in team.guide.items()]
    return "\n".join(lines)


class GitHubFileSource:
    """GitHub API로 저장소 파일 하나를 읽는다. 토큰은 `GITHUB_TOKEN` 환경변수에서 읽는다."""

    def __init__(self, token: str | None = None, timeout: float = 10):
        self._token, self.timeout = token, timeout

    def fetch(self, repo: str, path: str) -> str:
        token = self._token or os.getenv("GITHUB_TOKEN")
        if not token:
            raise TeamError("GitHub 토큰이 없다: host/.env에 GITHUB_TOKEN을 넣는다")
        request = urllib.request.Request(
            f"https://api.github.com/repos/{repo}/contents/{path}",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github.raw+json",
                     "X-GitHub-Api-Version": "2022-11-28"},
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return response.read().decode("utf-8")
        except urllib.error.HTTPError as e:
            reason = {401: "토큰이 틀렸거나 만료됐다", 403: "토큰에 이 저장소 읽기 권한이 없다",
                      404: f"저장소나 {path} 파일이 없다"}.get(e.code, f"GitHub 응답 {e.code}")
            raise TeamError(f"팀 파일을 읽지 못했다: {reason}") from e
        except (urllib.error.URLError, TimeoutError) as e:
            raise TeamError(f"팀 파일을 읽지 못했다: 네트워크 오류 ({e})") from e


class LocalFileSource:
    """저장소 대신 내 PC의 파일 하나를 읽는다. 토큰 없이 시험하거나 오프라인으로 시연할 때 쓴다
    (`AGENCY_TEAM_FILE` 환경변수)."""

    def __init__(self, path):
        self.path = path

    def fetch(self, repo: str, path: str) -> str:
        try:
            with open(self.path, encoding="utf-8") as f:
                return f.read()
        except OSError as e:
            raise TeamError(f"팀 파일을 읽지 못했다: {self.path} ({e.strerror})") from e


def default_source():
    local = os.getenv("AGENCY_TEAM_FILE")
    return LocalFileSource(local) if local else GitHubFileSource()


class TeamService:
    def __init__(self, source, clock=time.monotonic, ttl: float = CACHE_SECONDS):
        self.source, self.clock, self.ttl = source, clock, ttl
        self._cache: dict[str, tuple[float, Team]] = {}

    def team(self, repo: str) -> tuple[Team | None, str | None, bool]:
        """(팀, 오류 메시지, 오래된 내용인지)."""
        cached = self._cache.get(repo)
        if cached and self.clock() - cached[0] < self.ttl:
            return cached[1], None, False
        try:
            team = parse_team(self.source.fetch(repo, TEAM_PATH))
        except TeamError as e:
            if cached:
                return cached[1], str(e), True
            return None, str(e), False
        self._cache[repo] = (self.clock(), team)
        return team, None, False

    def status(self, repo: str, me: str) -> dict:
        if not repo:
            return {"ok": False, "error": "팀 저장소가 설정되지 않았다: 설정에서 owner/name을 넣는다", "repo": repo}
        team, error, stale = self.team(repo)
        if team is None:
            return {"ok": False, "error": error, "repo": repo}
        member = team.member(me) if me else None
        warnings = []
        if stale:
            warnings.append(f"마지막으로 읽은 팀 정보를 쓴다 — {error}")
        if me and member is None:
            warnings.append(f"설정한 나({me})가 팀원 목록에 없다")
        return {
            "ok": True, "repo": repo, "team": team.as_dict(),
            "me": member.as_dict() if member else None,
            "stale": stale, "warning": " · ".join(warnings) or None,
        }

    def prompt(self, repo: str, me: str) -> str:
        if not repo:
            return ""
        team, _, _ = self.team(repo)
        return team_prompt(team, me) if team else ""

