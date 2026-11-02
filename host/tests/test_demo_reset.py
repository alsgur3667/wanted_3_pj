"""시연 기록 정리(11/02) — 시연 프로젝트의 GitHub 저장소 · Notion 데이터베이스에서 연습으로 생긴 것만 지운다."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from agent_host.demo_reset import plan_reset, run_reset, seed_titles

GH = "https://api.github.com/repos/o/demo"
NT = "https://api.notion.com/v1"
DB = "40978aa9bb9480bca5bfe6818d213cad"
PROJECT = {"name": "쇼핑앱", "members": [
    {"id": "jisoo", "tracker": "notion", "target": DB},
    {"id": "hyunwoo", "tracker": "github", "target": "o/demo"},
    {"id": "seoyeon", "tracker": "slack", "target": ""},
]}
ENV = {"GITHUB_TOKEN": "ghp_x", "NOTION_TOKEN": "secret_x"}
SEEDS = {"쿠폰을 쓰면 배송비까지 할인됨", "주문 내역 정렬 옵션(최신순 · 금액순)"}


class FakeHttp:
    def __init__(self):
        self.calls = []
        self.archived = []

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url, body))
        if method == "GET" and url.startswith(f"{GH}/issues"):
            if "page=2" in url:
                return 200, []
            return 200, [
                {"number": 44, "title": "쿠폰 적용 후 결제 금액 이상"},
                {"number": 10, "title": "주문 내역 정렬 옵션(최신순 · 금액순)", "pull_request": {}},
                {"number": 9, "title": "다른 사람이 연 PR", "pull_request": {}},      # PR 은 지우지 않는다
                {"number": 2, "title": "쿠폰을 쓰면 배송비까지 할인됨"},
            ]
        if method == "POST" and url == f"{NT}/databases/{DB}/query":
            return 200, {"results": [
                {"id": "p1", "properties": {"이름": {"type": "title", "title": [{"plain_text": "진행 보고 — 현우 11/02"}]}}},
                {"id": "p2", "properties": {"Name": {"type": "title", "title": [{"plain_text": "[회의록] 점검 회의"}]}}},
            ], "has_more": False}
        if method == "PATCH" and url.startswith(f"{NT}/pages/"):
            self.archived.append(url.rsplit("/", 1)[1])
            return 200, {"archived": True}
        return 404, None


def test_seed_titles_come_from_seed_script():
    titles = seed_titles()
    assert "쿠폰을 쓰면 배송비까지 할인됨" in titles and "주문 내역 정렬 옵션(최신순 · 금액순)" in titles


def test_plan_lists_only_practice_issues_and_pages():
    plan = plan_reset(PROJECT, ENV, FakeHttp(), seeds=SEEDS)
    assert plan["github"] == {"repo": "o/demo", "issues": [{"number": 44, "title": "쿠폰 적용 후 결제 금액 이상"}]}
    assert plan["notion"]["target"] == DB
    assert [p["title"] for p in plan["notion"]["pages"]] == ["진행 보고 — 현우 11/02", "[회의록] 점검 회의"]
    assert plan["problems"] == []


def test_run_deletes_only_what_the_fresh_plan_allows():
    http, ran = FakeHttp(), []
    out = run_reset(PROJECT, ENV, http, numbers=[44, 2, 9], page_ids=["p1", "nope"], seeds=SEEDS,
                    runner=lambda args: ran.append(args) or 0)
    assert ran == [["gh", "issue", "delete", "44", "--repo", "o/demo", "--yes"]]   # 시드 #2 · PR #9 는 빼고
    assert http.archived == ["p1"]                                                 # 목록에 없는 id 는 빼고
    assert out["deleted"] == [44] and out["archived"] == ["p1"] and out["failed"] == []


def test_gh_failure_is_reported_not_raised():
    out = run_reset(PROJECT, ENV, FakeHttp(), numbers=[44], page_ids=[], seeds=SEEDS, runner=lambda args: 1)
    assert out["deleted"] == [] and "#44" in out["failed"][0]


def test_missing_tokens_and_targets_are_problems():
    plan = plan_reset({"name": "쇼핑앱", "members": [{"id": "hyunwoo", "tracker": "github", "target": "o/demo"}]},
                      {}, FakeHttp(), seeds=SEEDS)
    assert plan["github"] is None and plan["notion"] is None
    assert any("GITHUB_TOKEN" in p for p in plan["problems"])


def _client(tmp_path, monkeypatch, http):
    from agent_host import api
    from agent_host.llm import FakeLLM
    from tests.test_api import FakeTeamSource

    monkeypatch.setattr(api, "urllib_http", http)
    app = api.create_app(Path(__file__).resolve().parent.parent, FakeLLM([]), tmp_path / "h.db", tracker_env=ENV,
                         team_source=FakeTeamSource(), tracker_http=http, require_token=False)
    return TestClient(app, base_url="http://127.0.0.1:8765")


def test_api_preview_and_run(tmp_path, monkeypatch):
    from agent_host import demo_reset

    monkeypatch.setattr(demo_reset, "seed_titles", lambda: SEEDS)
    ran = []
    monkeypatch.setattr(demo_reset, "_gh", lambda args: ran.append(args) or 0)
    http = FakeHttp()
    c = _client(tmp_path, monkeypatch, http)
    h = {"X-Agent-Host": "1"}
    from agent_host.store import Store

    store = Store(tmp_path / "h.db")
    pid = next(p["id"] for p in store.list_projects("hyunwoo") if p["name"] == "쇼핑앱")
    store.set_connection(pid, "hyunwoo", "github", "o/demo")
    store.set_connection(pid, "jisoo", "notion", DB)
    plan = c.get("/demo/reset", headers=h).json()
    assert [i["number"] for i in plan["github"]["issues"]] == [44] and len(plan["notion"]["pages"]) == 2
    out = c.post("/demo/reset", json={"numbers": [44], "page_ids": ["p1", "p2"]}, headers=h).json()
    assert out["deleted"] == [44] and out["archived"] == ["p1", "p2"] and ran[0][:4] == ["gh", "issue", "delete", "44"]


def test_server_host_refuses(tmp_path):
    from agent_host import api
    from agent_host.llm import FakeLLM
    from tests.test_api import FakeTeamSource

    app = api.create_app(Path(__file__).resolve().parent.parent, FakeLLM([]), tmp_path / "s.db", tracker_env=ENV,
                         team_source=FakeTeamSource(), require_token=True)
    c = TestClient(app, base_url="http://127.0.0.1:8766")
    assert c.get("/demo/reset", headers={"X-Agent-Host": "1"}).status_code in (401, 403)
