"""팀 프로필(.agency/team.yaml): 검사, 저장소에서 읽기, 캐시, 매니저 지시문."""

from __future__ import annotations

import pytest

from agent_host.team import TeamError, TeamService, parse_team, team_prompt

GOOD = """
team: 쇼핑앱팀
members:
  - id: jisoo
    name: 지수
    role: non_dev
  - id: hyunwoo
    name: 현우
    role: dev
guide:
  tone: 짧게, 존댓말
  issue_labels: [bug, 요청]
"""


def test_정상_파일을_읽는다():
    team = parse_team(GOOD)
    assert team.name == "쇼핑앱팀"
    assert [(m.id, m.name, m.role) for m in team.members] == [("jisoo", "지수", "non_dev"), ("hyunwoo", "현우", "dev")]
    assert team.guide["tone"] == "짧게, 존댓말"


@pytest.mark.parametrize(
    "text, message",
    [
        ("members: []", "team"),
        ("team: 팀\nmembers: []", "팀원"),
        ("team: 팀\nmembers:\n  - id: a\n    name: 가\n    role: boss", "직군"),
        ("team: 팀\nmembers:\n  - id: a\n    name: 가\n    role: dev\n  - id: a\n    name: 나\n    role: dev", "중복"),
        ("team: 팀\nmembers:\n  - name: 가\n    role: dev", "id"),
        ("- 그냥 목록", "형식"),
        ("team: [깨짐", "YAML"),
    ],
)
def test_잘못된_파일은_이유와_함께_거부한다(text, message):
    with pytest.raises(TeamError) as e:
        parse_team(text)
    assert message in str(e.value)


class FakeSource:
    def __init__(self, text=GOOD, error=None):
        self.text, self.error, self.calls = text, error, 0

    def fetch(self, repo: str, path: str) -> str:
        self.calls += 1
        if self.error:
            raise TeamError(self.error)
        return self.text


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def test_저장소가_없으면_설정_필요():
    status = TeamService(FakeSource()).status(repo="", me="")
    assert status["ok"] is False and "저장소" in status["error"]


def test_읽은_결과에_나를_표시한다():
    status = TeamService(FakeSource()).status(repo="o/r", me="hyunwoo")
    assert status["ok"] is True
    assert status["team"]["name"] == "쇼핑앱팀"
    assert status["me"] == {"id": "hyunwoo", "name": "현우", "role": "dev"}


def test_모르는_나는_비워_두고_알려준다():
    status = TeamService(FakeSource()).status(repo="o/r", me="nobody")
    assert status["ok"] is True and status["me"] is None and "팀원 목록에 없다" in status["warning"]


def test_5분_동안은_다시_읽지_않는다():
    source, clock = FakeSource(), Clock()
    service = TeamService(source, clock=clock)
    service.status(repo="o/r", me="")
    clock.now = 299
    service.status(repo="o/r", me="")
    assert source.calls == 1
    clock.now = 301
    service.status(repo="o/r", me="")
    assert source.calls == 2


def test_저장소를_바꾸면_새로_읽는다():
    source = FakeSource()
    service = TeamService(source)
    service.status(repo="o/r", me="")
    service.status(repo="o/other", me="")
    assert source.calls == 2


def test_읽기에_실패하면_마지막_내용을_쓰고_알린다():
    source, clock = FakeSource(), Clock()
    service = TeamService(source, clock=clock)
    service.status(repo="o/r", me="")
    source.error, clock.now = "네트워크 오류", 400
    status = service.status(repo="o/r", me="")
    assert status["ok"] is True and status["stale"] is True and "네트워크 오류" in status["warning"]


def test_처음부터_읽지_못하면_오류():
    status = TeamService(FakeSource(error="토큰이 없다")).status(repo="o/r", me="")
    assert status["ok"] is False and "토큰" in status["error"]


def test_매니저_지시문에_팀_정보를_넣는다():
    prompt = team_prompt(parse_team(GOOD), me_id="jisoo")
    assert "쇼핑앱팀" in prompt
    assert "현우(개발자)" in prompt and "지수(비개발자)" in prompt
    assert "지금 말하는 사람: 지수(비개발자)" in prompt
    assert "짧게, 존댓말" in prompt


def test_나를_모르면_말하는_사람_줄을_넣지_않는다():
    assert "지금 말하는 사람" not in team_prompt(parse_team(GOOD), me_id="")


def test_로컬_파일_소스는_파일을_그대로_읽는다(tmp_path):
    from agent_host.team import LocalFileSource

    path = tmp_path / "team.yaml"
    path.write_text(GOOD, encoding="utf-8")
    assert parse_team(LocalFileSource(path).fetch("아무거나", ".agency/team.yaml")).name == "쇼핑앱팀"
    with pytest.raises(TeamError):
        LocalFileSource(tmp_path / "없음.yaml").fetch("o/r", ".agency/team.yaml")


def test_실제_팀_파일과_예시_파일은_검사를_통과한다():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    for path in [root / ".agency" / "team.yaml", root / "docs" / "examples" / "team-shopping.yaml"]:
        assert parse_team(path.read_text(encoding="utf-8")).members


def test_팀_파일의_이슈_형식을_읽는다():
    team = parse_team(GOOD + "issue_format:\n  bug: |\n    문제: {현상}\n")
    assert team.issue_format == {"bug": "문제: {현상}\n"} and parse_team(GOOD).issue_format == {}
    with pytest.raises(TeamError, match="issue_format"):
        parse_team(GOOD + "issue_format: [깨짐]\n")
