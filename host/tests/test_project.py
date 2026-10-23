"""프로젝트 작업 공간: 매니저 지시문, LLM용 메시지, 채널에 글 남기기."""

from __future__ import annotations

from agent_host.project import Workspace, mentions_manager, project_prompt, tracker_label
from agent_host.store import Store
from agent_host.trackers import GitHubTracker


class GuideSource:
    def fetch(self, repo, path):
        return "team: x\nmembers:\n  - {id: a, name: A, role: dev}\nguide:\n  tone: 짧게\n"


def setup(tmp_path, **kw):
    store = Store(tmp_path / "host.db")
    store.ensure_demo()
    project = store.create_project("쇼핑앱", "github", "o/r", "존댓말로", ["jisoo", "hyunwoo"], "non_dev")
    return store, project


def test_지시문에_프로젝트_구성원_말하는_사람_채널_보관소가_들어간다(tmp_path):
    store, project = setup(tmp_path)
    dev_channel = store.find_channel(project["id"], "개발")
    conv = store.get_conversation(dev_channel["id"])
    text = Workspace(store).prompt(conv, "hyunwoo")
    assert "«쇼핑앱» 프로젝트에 붙은 전담 매니저" in text
    assert "구성원: 지수(비개발자 · 기획), 현우(개발자 · 개발)" in text
    assert "지금 말하는 사람: 현우(개발자 · 개발)" in text
    assert "#개발 채널" in text and "작업 보관소: GitHub o/r" in text and "- 존댓말로" in text


def test_팀_채팅에서는_불렸을_때만_짧게_답하라고_한다(tmp_path):
    store, project = setup(tmp_path)
    text = Workspace(store).prompt(store.get_conversation(project["team_chat_id"]), "jisoo")
    assert "팀 채팅" in text and "@매니저" in text


def test_프로젝트_밖_대화는_맥락이_없다(tmp_path):
    store, _ = setup(tmp_path)
    assert Workspace(store).prompt(store.create_conversation("non_dev"), "jisoo") == ""


def test_저장소의_팀_지침을_덧붙인다(tmp_path):
    from agent_host.team import TeamService

    store, project = setup(tmp_path)
    conv = store.get_conversation(project["channels"][0]["id"])
    assert "- tone: 짧게" in Workspace(store, TeamService(GuideSource())).prompt(conv, None)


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


def test_보관소와_라벨(tmp_path):
    store, project = setup(tmp_path)
    assert isinstance(Workspace(store, env={"GITHUB_TOKEN": "t"}).tracker(project), GitHubTracker)
    assert tracker_label({"tracker": "none", "target": ""}) == "연결 안 함"
    assert "대상 미설정" in tracker_label({"tracker": "jira", "target": ""})
    assert mentions_manager("@매니저 이거 이슈로") and not mentions_manager("매니저님")


def test_지시문은_구성원이_없어도_만든다():
    project = {"name": "P", "members": [], "tracker": "none", "target": "", "guide": ""}
    assert "«P»" in project_prompt(project, None, {"kind": "manager", "channel": "요청"})
