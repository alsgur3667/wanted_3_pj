"""프로젝트 작업 공간: 매니저 지시문, LLM용 메시지, 사람마다 작업 도구, 채널에 글 남기기, 예전 팀 저장소 살리기."""

from __future__ import annotations

from pathlib import Path

import pytest

from agent_host.project import Workspace, mentions_manager, project_prompt, restore_team_project, tracker_label
from agent_host.store import Store
from agent_host.team import TeamService
from agent_host.trackers import GitHubTracker, SlackTracker, TrackerError

HOST_DIR = Path(__file__).resolve().parent.parent

TEAM_FILE = """team: AI Agency 팀
members:
  - {id: alsgur3667, name: 고민혁, role: dev}
  - {id: pjh6954, name: 박준호, role: dev}
guide:
  tone: 짧게
"""


class TeamSource:
    def __init__(self, fail=False):
        self.fail, self.calls = fail, 0

    def fetch(self, repo, path):
        self.calls += 1
        if self.fail:
            from agent_host.team import TeamError
            raise TeamError("네트워크 오류")
        return TEAM_FILE


def setup(tmp_path):
    store = Store(tmp_path / "host.db")
    store.ensure_demo()
    project = store.create_project("쇼핑앱", "존댓말로", ["jisoo", "hyunwoo"], "non_dev")
    store.set_connection(project["id"], "hyunwoo", "github", "o/r")
    store.set_connection(project["id"], "jisoo", "slack", "")
    return store, store.get_project(project["id"])


def test_지시문에_프로젝트_구성원_말하는_사람_채널_작업_도구가_들어간다(tmp_path):
    store, project = setup(tmp_path)
    conv = store.get_conversation(store.find_channel(project["id"], "개발")["id"])
    text = Workspace(store).prompt(conv, "hyunwoo")
    assert "«쇼핑앱» 프로젝트에 붙은 전담 매니저" in text
    assert "구성원: 지수(비개발자 · 기획), 현우(개발자 · 개발)" in text
    assert "지금 말하는 사람: 현우(개발자 · 개발)" in text
    assert "#개발 채널" in text and "- 존댓말로" in text
    assert "작업 도구(사람마다): 지수 Slack(연결 대상 없음)" in text and "현우 GitHub o/r" in text


def test_팀_채팅에서는_불렸을_때만_짧게_답하라고_한다(tmp_path):
    store, project = setup(tmp_path)
    text = Workspace(store).prompt(store.get_conversation(project["team_chat_id"]), "jisoo")
    assert "팀 채팅" in text and "@매니저" in text


def test_프로젝트_밖_대화는_맥락이_없다(tmp_path):
    store, _ = setup(tmp_path)
    assert Workspace(store).prompt(store.create_conversation("non_dev"), "jisoo") == ""


def test_구성원이_고른_저장소의_팀_지침을_덧붙인다(tmp_path):
    store, project = setup(tmp_path)
    conv = store.get_conversation(project["channels"][0]["id"])
    assert "- tone: 짧게" in Workspace(store, TeamService(TeamSource())).prompt(conv, None)


def test_LLM에는_작성자를_이름으로_붙여_보내고_다른_칸은_뺀다(tmp_path):
    store, _ = setup(tmp_path)
    out = Workspace(store).for_llm([
        {"role": "user", "content": "버튼이 안 눌려요", "author": "jisoo"},
        {"role": "assistant", "content": "보고", "report_by": "hyunwoo"},
        {"role": "user", "content": "작성자 없음"},
    ])
    assert out == [{"role": "user", "content": "[지수] 버튼이 안 눌려요"}, {"role": "assistant", "content": "보고"},
                   {"role": "user", "content": "작성자 없음"}]


def test_채널에_글을_남기고_없으면_만든다(tmp_path):
    store, project = setup(tmp_path)
    ws = Workspace(store)
    ws.post_to_channel(project["id"], "진행", "로그인 고침", by="hyunwoo")
    progress = store.find_channel(project["id"], "진행")
    assert store.messages(progress["id"]) == [{"role": "assistant", "content": "로그인 고침", "report_by": "hyunwoo"}]
    ws.post_to_channel(project["id"], "공지", "새 채널")
    assert store.find_channel(project["id"], "공지") is not None


def test_작업_도구는_말한_사람이_고른_것을_쓴다(tmp_path):
    store, project = setup(tmp_path)
    ws = Workspace(store, env={"GITHUB_TOKEN": "t", "SLACK_BOT_TOKEN": "s"})
    assert isinstance(ws.tracker(project, "hyunwoo"), GitHubTracker)
    with pytest.raises(TrackerError, match="지수의 작업 도구: Slack 연결 대상이 비어"):
        ws.tracker(project, "jisoo")
    with pytest.raises(TrackerError, match="연결되지 않았다"):
        ws.tracker(project, "seoyeon")  # 구성원이 아니면 연결 없음


def test_작업_도구에_임베딩을_넘긴다(tmp_path):
    """비슷한 이슈 찾기(#151): 호스트가 만든 임베딩 연결을 사람마다 만드는 GitHub 어댑터가 함께 쓴다."""
    store, project = setup(tmp_path)
    embedder = object()
    ws = Workspace(store, env={"GITHUB_TOKEN": "t"}, embedder=embedder)
    assert ws.tracker(project, "hyunwoo").embedder is embedder
    github = [t for _, t in ws.team_trackers(project) if isinstance(t, GitHubTracker)]
    assert github and all(t.embedder is embedder for t in github)
    assert Workspace(store, env={"GITHUB_TOKEN": "t"}).tracker(project, "hyunwoo").embedder is None


def test_앱은_EMBED_BASE_URL_이_있으면_임베딩을_만든다(tmp_path, monkeypatch):
    from agent_host import api
    from agent_host.embed import Embedder
    from agent_host.llm import FakeLLM

    seen = []
    real = api.Workspace

    def spy(*args, **kwargs):
        ws = real(*args, **kwargs)
        seen.append(ws)
        return ws

    monkeypatch.setattr(api, "Workspace", spy)
    monkeypatch.setenv("EMBED_BASE_URL", "http://127.0.0.1:8220/v1")
    api.create_app(HOST_DIR, FakeLLM([]), tmp_path / "a.db", tracker_env={}, require_token=False)
    assert isinstance(seen[-1].embedder, Embedder)
    monkeypatch.delenv("EMBED_BASE_URL")
    api.create_app(HOST_DIR, FakeLLM([]), tmp_path / "b.db", tracker_env={}, require_token=False)
    assert seen[-1].embedder is None


def test_팀원들의_작업_도구는_같은_것을_한_번만(tmp_path):
    store, project = setup(tmp_path)
    store.set_connection(project["id"], "jisoo", "github", "o/r")  # 현우와 같은 저장소
    tools = Workspace(store, env={"GITHUB_TOKEN": "t"}).team_trackers(store.get_project(project["id"]))
    assert len(tools) == 1 and isinstance(tools[0][1], GitHubTracker)
    store.set_connection(project["id"], "jisoo", "slack", "C1")
    tools = Workspace(store, env={"GITHUB_TOKEN": "t"}).team_trackers(store.get_project(project["id"]))
    assert isinstance(tools[0][1], TrackerError)  # 지수의 Slack은 토큰이 없다
    assert isinstance(Workspace(store, env={"GITHUB_TOKEN": "t", "SLACK_BOT_TOKEN": "s"})
                      .team_trackers(store.get_project(project["id"]))[0][1], SlackTracker)


def test_라벨과_부르기():
    assert tracker_label({"tracker": "none", "target": ""}) == "연결 안 함"
    assert tracker_label({"tracker": "jira", "target": ""}) == "Jira(연결 대상 없음)"
    assert tracker_label({"tracker": "slack", "target": "C1"}) == "Slack C1"
    assert mentions_manager("@매니저 이거 이슈로") and not mentions_manager("매니저님")


def test_지시문은_구성원이_없어도_만든다():
    project = {"name": "P", "members": [], "guide": ""}
    assert "«P»" in project_prompt(project, None, {"kind": "manager", "channel": "요청"})


def test_예전에_연결한_팀_저장소를_프로젝트로_살린다_한_번만(tmp_path):
    store = Store(tmp_path / "host.db")
    store.ensure_demo()
    assert restore_team_project(store, TeamService(TeamSource())) is None  # 설정한 저장소가 없다
    store.set_config("team_repo", "alsgur3667/wanted_3_pj")
    project = restore_team_project(store, TeamService(TeamSource()))
    assert project["name"] == "AI Agency 팀"
    assert [(m["id"], m["tracker"], m["target"]) for m in project["members"]] == [
        ("alsgur3667", "github", "alsgur3667/wanted_3_pj"), ("pjh6954", "github", "alsgur3667/wanted_3_pj")]
    assert store.get_account("alsgur3667")["name"] == "고민혁"
    assert restore_team_project(store, TeamService(TeamSource())) is None  # 두 번 하지 않는다
    assert len(store.list_projects("alsgur3667")) == 1


def test_팀_파일을_못_읽으면_다음에_다시_해_본다(tmp_path):
    store = Store(tmp_path / "host.db")
    store.set_config("team_repo", "o/r")
    assert restore_team_project(store, TeamService(TeamSource(fail=True))) is None
    assert store.get_config("team_restored") == ""
    assert restore_team_project(store, TeamService(TeamSource()))["name"] == "AI Agency 팀"


def test_팀_맥락에는_설정_안내_문구를_넣지_않는다():
    """10/28 지시문 녹화: 모든 LLM 호출의 팀 맥락에 «채널 ID(예: C0123ABCD, 채널 정보 맨 아래)» 같은 화면 안내가 들어갔다.
    안내는 앱 설정 화면(api /trackers 의 hint)과 실패한 도구 결과에만 둔다."""
    from agent_host.trackers import TARGET_HINTS
    for kind, hint in TARGET_HINTS.items():
        assert hint not in tracker_label({"tracker": kind, "target": ""})


class FormatTeamSource(TeamSource):
    def fetch(self, repo, path):
        return TEAM_FILE + "issue_format:\n  bug: \"저장소 {현상}\"\n  design: \"저장소 디자인 {화면} {우선순위}\"\n"


def test_이슈_형식은_앱_설정_저장소_파일_기본값_순서(tmp_path):
    from agent_host.issue_format import DEFAULT_FORMATS
    store, project = setup(tmp_path)
    store.update_project(project["id"], name="쇼핑앱", guide="존댓말로", members=["jisoo", "hyunwoo"],
                         issue_format={"bug": "앱 {현상}"})
    ws = Workspace(store, teams=TeamService(FormatTeamSource()))
    formats = ws.issue_formats(store.get_project(project["id"]))
    assert formats["bug"] == "앱 {현상}" and formats["design"] == "저장소 디자인 {화면} {우선순위}"
    assert formats["feature"] == DEFAULT_FORMATS["feature"]
    conv = store.get_conversation(store.find_channel(project["id"], "개발")["id"])
    assert "이슈 칸(팀 형식" in ws.prompt(conv, "hyunwoo") and "우선순위" in ws.prompt(conv, "hyunwoo")


def test_기본_형식이면_팀_맥락에_이슈_칸_줄이_없다(tmp_path):
    store, project = setup(tmp_path)
    conv = store.get_conversation(store.find_channel(project["id"], "개발")["id"])
    assert "이슈 칸" not in Workspace(store).prompt(conv, "hyunwoo")


def test_연결_대상을_비워_둔_팀원은_남길_곳에서_뺀다(tmp_path):
    """서연이 Slack 을 고르기만 하고 채널 ID 를 비워 두면, 남길 때마다 «남기지 못함»이 떴다(11/02 시연 세 번).
    아직 연결하지 않은 것이므로 실패로 세지 않고 건너뛴다. 토큰이 없는 것처럼 설정이 틀린 것은 그대로 알린다."""
    store, project = setup(tmp_path)          # 지수: slack, 대상 비어 있음
    tools = Workspace(store, env={"GITHUB_TOKEN": "t"}).team_trackers(project)
    assert [m["id"] for m, _ in tools] == ["hyunwoo"] and isinstance(tools[0][1], GitHubTracker)
