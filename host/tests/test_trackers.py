"""작업 보관소 어댑터: GitHub · Notion · Jira. 가짜 HTTP로 요청 모양과 응답 해석을 본다."""

from __future__ import annotations

import base64

import pytest

from agent_host.trackers import (GitHubTracker, JiraTracker, NotionTracker, SlackTracker, TrackerError,
                                 configured, make_tracker)


class FakeHttp:
    """(메서드, 주소 앞부분) → (상태, 응답). 받은 요청을 기록한다."""

    def __init__(self, routes: dict):
        self.routes, self.calls = routes, []

    def __call__(self, method, url, headers, body):
        self.calls.append((method, url, headers, body))
        for (m, prefix), answer in self.routes.items():
            if m == method and url.startswith(prefix):
                return answer
        return 404, None


GH = "https://api.github.com/repos/o/r"


def test_GitHub_목록은_PR을_빼고_만들기와_댓글은_이슈로():
    http = FakeHttp({
        ("GET", f"{GH}/issues"): (200, [
            {"number": 3, "title": "로그인 버튼", "html_url": "u3"},
            {"number": 4, "title": "PR", "html_url": "u4", "pull_request": {}},
        ]),
        ("POST", f"{GH}/issues/3/comments"): (201, {"html_url": "c1"}),
        ("POST", f"{GH}/issues"): (201, {"number": 5, "title": "새 일", "html_url": "u5"}),
    })
    gh = GitHubTracker("o/r", "tok", http)
    assert [(i.key, i.title) for i in gh.list_items()] == [("#3", "로그인 버튼")]
    assert gh.create_item("새 일", "본문").key == "#5"
    assert http.calls[-1][3] == {"title": "새 일", "body": "본문"}
    assert gh.comment("#3", "진행 보고") == "c1"
    assert http.calls[0][2]["Authorization"] == "Bearer tok"
    with pytest.raises(TrackerError, match="이슈 번호"):
        gh.comment("abc", "x")


def test_GitHub_권한_오류는_알아듣게():
    gh = GitHubTracker("o/r", "tok", FakeHttp({("POST", f"{GH}/issues"): (403, {"message": "no"})}))
    with pytest.raises(TrackerError, match="GitHub: 토큰에 권한이 없다"):
        gh.create_item("a", "b")


NOTION = "https://api.notion.com/v1"


def test_Notion은_제목_칸을_찾아_페이지를_만든다():
    http = FakeHttp({
        ("GET", f"{NOTION}/databases/db1"): (200, {"properties": {"상태": {"type": "status"}, "이름": {"type": "title"}}}),
        ("POST", f"{NOTION}/databases/db1/query"): (200, {"results": [
            {"id": "p1", "url": "n1", "properties": {"이름": {"title": [{"plain_text": "결제 "}, {"plain_text": "오류"}]}}},
        ]}),
        ("POST", f"{NOTION}/pages"): (200, {"id": "p2", "url": "n2"}),
        ("POST", f"{NOTION}/comments"): (200, {"id": "c"}),
    })
    notion = NotionTracker("db-1", "tok", http)  # 하이픈은 떼고 쓴다
    assert [(i.key, i.title) for i in notion.list_items()] == [("p1", "결제 오류")]
    made = notion.create_item("진행 보고", "첫 줄\n둘째 줄")
    assert made.url == "n2"
    page = http.calls[-1][3]
    assert page["properties"] == {"이름": {"title": [{"text": {"content": "진행 보고"}}]}}
    assert [b["paragraph"]["rich_text"][0]["text"]["content"] for b in page["children"]] == ["첫 줄", "둘째 줄"]
    assert http.calls[-1][2]["Notion-Version"] == "2022-06-28"
    notion.comment("p1", "댓글")
    assert http.calls[-1][3]["parent"] == {"page_id": "p1"}
    assert sum(1 for c in http.calls if c[0] == "GET") == 1  # 제목 칸은 한 번만 찾는다


def test_Notion_긴_글은_2000자씩_나눈다():
    http = FakeHttp({("GET", f"{NOTION}/databases/db"): (200, {"properties": {"Name": {"type": "title"}}}),
                     ("POST", f"{NOTION}/pages"): (200, {"id": "p", "url": "u"})})
    NotionTracker("db", "tok", http).create_item("t", "가" * 4500)
    assert [len(b["paragraph"]["rich_text"][0]["text"]["content"]) for b in http.calls[-1][3]["children"]] == [2000, 2000, 500]


JIRA = "https://team.atlassian.net"


def test_Jira는_Basic_인증과_ADF로_쓴다():
    http = FakeHttp({
        ("GET", f"{JIRA}/rest/api/3/search/jql"): (200, {"issues": [
            {"key": "SHOP-1", "fields": {"summary": "장바구니", "status": {"name": "진행 중"}}}]}),
        ("POST", f"{JIRA}/rest/api/3/issue/SHOP-1/comment"): (201, {}),
        ("POST", f"{JIRA}/rest/api/3/issue"): (201, {"key": "SHOP-2"}),
    })
    jira = JiraTracker("shop", JIRA + "/", "a@b.c", "tok", http)
    items = jira.list_items()
    assert (items[0].key, items[0].state, items[0].url) == ("SHOP-1", "진행 중", f"{JIRA}/browse/SHOP-1")
    assert "project%20%3D%20SHOP" in http.calls[0][1]
    assert http.calls[0][2]["Authorization"] == "Basic " + base64.b64encode(b"a@b.c:tok").decode()
    made = jira.create_item("새 일", "한 줄\n\n두 줄")
    fields = http.calls[-1][3]["fields"]
    assert made.key == "SHOP-2" and fields["project"] == {"key": "SHOP"} and fields["issuetype"] == {"name": "Task"}
    assert [p["content"] for p in fields["description"]["content"]] == [
        [{"type": "text", "text": "한 줄"}], [], [{"type": "text", "text": "두 줄"}]]
    assert jira.comment("shop-1", "보고") == f"{JIRA}/browse/SHOP-1"
    with pytest.raises(TrackerError, match="이슈 키"):
        jira.comment("12", "x")


ENV = {"GITHUB_TOKEN": "g", "NOTION_TOKEN": "n", "JIRA_BASE_URL": JIRA, "JIRA_EMAIL": "e", "JIRA_API_TOKEN": "j",
       "SLACK_BOT_TOKEN": "s"}


def test_연결을_만들_수_없으면_이유를_알려_준다():
    with pytest.raises(TrackerError, match="연결되지 않았다"):
        make_tracker("none", "x", ENV)
    with pytest.raises(TrackerError, match="대상이 비어"):
        make_tracker("github", " ", ENV)
    with pytest.raises(TrackerError, match="JIRA_EMAIL"):
        make_tracker("jira", "SHOP", {**ENV, "JIRA_EMAIL": ""})
    assert isinstance(make_tracker("github", "o/r", ENV), GitHubTracker)
    assert isinstance(make_tracker("notion", "db", ENV), NotionTracker)
    assert isinstance(make_tracker("jira", "SHOP", ENV), JiraTracker)
    assert isinstance(make_tracker("slack", "#C1", ENV), SlackTracker)
    with pytest.raises(TrackerError, match="SLACK_BOT_TOKEN"):
        make_tracker("slack", "C1", {})


def test_토큰이_있는지만_알려_준다():
    assert configured({"GITHUB_TOKEN": "g"}) == {"github": True, "notion": False, "jira": False, "confluence": False,
                                                 "slack": False}
    assert configured(ENV) == {"github": True, "notion": True, "jira": True, "confluence": True, "slack": True}


SLACK = "https://slack.com/api"


def test_Slack은_채널_메시지와_스레드_답글로_쓴다():
    http = FakeHttp({
        ("GET", f"{SLACK}/conversations.history"): (200, {"ok": True, "messages": [
            {"ts": "1.1", "text": "배포 끝\n자세한 내용"}, {"ts": "1.2", "text": ""}]}),
        ("POST", f"{SLACK}/chat.postMessage"): (200, {"ok": True, "ts": "2.0"}),
        ("GET", f"{SLACK}/chat.getPermalink"): (200, {"ok": True, "permalink": "https://x.slack.com/p2"}),
    })
    slack = SlackTracker("#C1", "tok", http)  # 앞의 #은 뗀다
    assert slack.where() == "Slack 채널 C1"
    assert [(i.key, i.title) for i in slack.list_items()] == [("1.1", "배포 끝"), ("1.2", "(첨부)")]
    made = slack.create_item("진행 보고", "로그인 고침")
    assert (made.key, made.url) == ("2.0", "https://x.slack.com/p2")
    posted = [c for c in http.calls if c[1].endswith("chat.postMessage")][-1][3]
    assert posted == {"channel": "C1", "text": "*진행 보고*\n로그인 고침"}
    slack.comment("1.1", "답글")
    assert [c for c in http.calls if c[1].endswith("chat.postMessage")][-1][3]["thread_ts"] == "1.1"
    assert http.calls[0][2]["Authorization"] == "Bearer tok"


def test_Slack_오류는_200이어도_알아듣게():
    slack = SlackTracker("C1", "tok", FakeHttp({("POST", f"{SLACK}/chat.postMessage"): (200, {"ok": False, "error": "not_in_channel"})}))
    with pytest.raises(TrackerError, match="봇이 채널에 없다"):
        slack.create_item("a", "b")


def test_GitHub_찾기는_닫힌_이슈와_PR까지_낱말이_모두_든_것만():
    http = FakeHttp({("GET", f"{GH}/issues"): (200, [
        {"number": 2, "title": "쿠폰을 쓰면 배송비까지 할인됨", "html_url": "u2", "state": "closed", "body": None},
        {"number": 8, "title": "여러 장 같이 쓰기", "html_url": "u8", "state": "open", "body": "쿠폰 두 장을 같이"},
        {"number": 5, "title": "로그인 유지", "html_url": "u5", "state": "open", "body": "쿠폰 없음"},
        {"number": 9, "title": "쿠폰 계산 PR", "html_url": "u9", "state": "closed", "pull_request": {"merged_at": "t"}},
        {"number": 10, "title": "쿠폰 PR 대기", "html_url": "u10", "state": "open", "pull_request": {"merged_at": None}},
        {"number": 11, "title": "쿠폰 PR 닫힘", "html_url": "u11", "state": "closed", "pull_request": {"merged_at": None}},
    ])})
    gh = GitHubTracker("o/r", "tok", http)
    # «쿠폰»으로 «쿠폰을»도 찾는다(GitHub 검색 API는 못 찾는다)
    assert [(i.key, i.state) for i in gh.search_items(" 쿠폰 ")] == [
        ("#2", "닫힘"), ("#8", "열림"), ("#5", "열림"), ("#9", "PR 병합"), ("#10", "PR 열림"), ("#11", "PR 닫힘")]
    assert http.calls[0][1] == f"{GH}/issues?state=all&per_page=100"
    assert [i.key for i in gh.search_items("쿠폰 배송비")] == ["#2"]
    assert [i.key for i in gh.search_items("쿠폰", limit=2)] == ["#2", "#8"]


def test_찾기는_낱말이_있어야_하고_아직_GitHub만():
    with pytest.raises(TrackerError, match="찾을 낱말"):
        GitHubTracker("o/r", "tok", FakeHttp({})).search_items("  ")
    with pytest.raises(TrackerError, match="아직 GitHub만"):
        JiraTracker("SHOP", "https://x.atlassian.net", "a@b", "t", FakeHttp({})).search_items("쿠폰")


def test_GitHub_비슷한_항목은_제목_낱말이_많이_겹치는_순서로():
    http = FakeHttp({("GET", f"{GH}/issues"): (200, [
        {"number": 8, "title": "쿠폰 여러 장 같이 쓰기", "html_url": "u8", "state": "open", "body": "할인 순서"},
        {"number": 2, "title": "쿠폰을 쓰면 배송비까지 할인됨", "html_url": "u2", "state": "closed",
         "body": "상품 금액에만 적용해야 한다. 원인: 할인을 계산"},
        {"number": 6, "title": "주문 내역 금액순 정렬", "html_url": "u6", "state": "open", "body": ""},
        {"number": 1, "title": "장바구니 합계", "html_url": "u1", "state": "closed", "body": None},
    ])})
    gh = GitHubTracker("o/r", "tok", http)
    # 한 글자 낱말(«시»)은 빼고, 두 낱말 이상 겹치는 것만
    assert [(i.key, i.state) for i in gh.similar_items("쿠폰 적용 시 금액 계산 오류")] == [("#2", "닫힘")]
    # 낱말이 하나면 하나만 겹쳐도
    assert [i.key for i in gh.similar_items("쿠폰")] == ["#8", "#2"]
    assert gh.similar_items("  시 ") == []
    with pytest.raises(TrackerError, match="아직 GitHub만"):
        JiraTracker("SHOP", "https://x.atlassian.net", "a@b", "t", FakeHttp({})).similar_items("쿠폰")


class FakeEmbedder:
    """글 → 벡터 표. 표에 없는 글이면 시험이 바로 실패한다. down 이면 서버가 꺼진 것처럼 EmbedUnavailable."""

    def __init__(self, vectors: dict, min_score: float = 0.70, down: bool = False, search_min: float = 0.60):
        self.vectors, self.min_score, self.down, self.calls = vectors, min_score, down, []
        self.search_min = search_min

    def embed(self, texts):
        from agent_host.embed import EmbedUnavailable

        self.calls.append(list(texts))
        if self.down:
            raise EmbedUnavailable("꺼짐")
        return [self.vectors[t] for t in texts]


DEMO_ISSUES = [
    {"number": 8, "title": "쿠폰 여러 장 같이 쓰기", "html_url": "u8", "state": "open", "body": "할인 순서"},
    {"number": 4, "title": "결제 완료 화면 디자인 개선", "html_url": "u4", "state": "open",
     "body": "결제 완료 후 주문 번호가 한눈에 안 들어온다"},
    {"number": 2, "title": "쿠폰을 쓰면 배송비까지 할인됨", "html_url": "u2", "state": "closed", "body": ""},
]


def test_GitHub_비슷한_항목은_임베딩이_있으면_제목과의_유사도가_기준값_이상인_것만():
    """P-request-1(10/28 서버 1921): 주문 번호 버그를 낱말이 겹치는 디자인 이슈 #4 와 같은 일로 봐 되물었다.
    뜻으로 비교하면 기준값(0.70) 아래라 비슷하다고 보지 않는다. 디자인 요청(S1-4)은 #4 와 가까워 그대로 알린다."""
    bug, design = "결제 완료 화면에서 주문 번호가 안 보여요", "결제 완료 화면 글씨가 작아서 주문 번호가 안 보여요"
    e = FakeEmbedder({
        bug: [1.0, 0.0, 0.0], design: [0.0, 1.0, 0.0],
        "쿠폰 여러 장 같이 쓰기": [0.0, 0.0, 1.0],
        "결제 완료 화면 디자인 개선": [0.6, 0.8, 0.0],        # bug 와 0.60 · design 과 0.80
        "쿠폰을 쓰면 배송비까지 할인됨": [0.0, 0.3, 0.954],
    })
    gh = GitHubTracker("o/r", "tok", FakeHttp({("GET", f"{GH}/issues"): (200, DEMO_ISSUES)}), embedder=e)
    assert gh.find_similar(bug).same == []      # 같은 일 후보는 임베딩만(관련 항목에는 낱말 겹침으로 #4 가 남는다)
    assert [i.key for i in gh.similar_items(design)] == ["#4"]
    # 이슈 쪽은 제목만 비교한다(본문까지 넣으면 버그 · 디자인 요청이 #4 와 0.63 · 0.65 로 붙었다, 10/29 KURE-v1)
    assert e.calls[0] == [bug, "쿠폰 여러 장 같이 쓰기", "결제 완료 화면 디자인 개선", "쿠폰을 쓰면 배송비까지 할인됨"]


def test_GitHub_비슷한_항목은_유사도가_높은_순서로_limit_개까지():
    e = FakeEmbedder({"쿠폰 여러 장": [0.0, 0.0, 1.0], "쿠폰 여러 장 같이 쓰기": [0.0, 0.0, 1.0],
                      "결제 완료 화면 디자인 개선": [1.0, 0.0, 0.0], "쿠폰을 쓰면 배송비까지 할인됨": [0.0, 0.6, 0.8]})
    gh = GitHubTracker("o/r", "tok", FakeHttp({("GET", f"{GH}/issues"): (200, DEMO_ISSUES)}), embedder=e)
    assert [i.key for i in gh.similar_items("쿠폰 여러 장")] == ["#8", "#2"]
    assert [i.key for i in gh.similar_items("쿠폰 여러 장", limit=1)] == ["#8"]
    assert gh.similar_items("   ") == []


def test_GitHub_임베딩_서버가_꺼져_있으면_낱말_겹침으로_찾는다():
    gh = GitHubTracker("o/r", "tok", FakeHttp({("GET", f"{GH}/issues"): (200, DEMO_ISSUES)}),
                       embedder=FakeEmbedder({}, down=True))
    assert [i.key for i in gh.similar_items("쿠폰")] == ["#8", "#2"]


LOGIN_ISSUES = [
    {"number": 5, "title": "로그인 유지(자동 로그인)", "html_url": "u5", "state": "open", "body": "이번 배포 범위는 아니다"},
    {"number": 8, "title": "쿠폰 여러 장 같이 쓰기", "html_url": "u8", "state": "open", "body": "할인 순서"},
]


def test_find_similar_같은_일은_임베딩만_관련_항목은_낱말_겹침도_더한다():
    """P-change-2(10/29 서버 0951): #5 와 0.66 이라 임베딩만 쓰면 빠져 분류가 «이미 범위 밖으로 정한 일»을 몰랐다.
    관련 항목(분류용)은 낱말 겹침도 더해 놓치지 않고, 같은 일 후보(요청 정리용)는 임베딩 기준값만 본다."""
    text = "자동 로그인 이번 배포에 꼭 넣어 주세요"
    e = FakeEmbedder({text: [1.0, 0.0], "로그인 유지(자동 로그인)": [0.66, 0.7513], "쿠폰 여러 장 같이 쓰기": [0.0, 1.0]})
    found = GitHubTracker("o/r", "tok", FakeHttp({("GET", f"{GH}/issues"): (200, LOGIN_ISSUES)}), embedder=e).find_similar(text)
    assert (found.same, [i.key for i in found.related], found.by) == ([], ["#5"], "embed")


def test_find_similar_디자인_요청은_같은_일_버그는_아니다():
    bug, design = "결제 완료 화면에서 주문 번호가 안 보여요", "결제 완료 화면 글씨가 작아서 주문 번호가 안 보여요"
    e = FakeEmbedder({bug: [1.0, 0.0, 0.0], design: [0.0, 1.0, 0.0], "쿠폰 여러 장 같이 쓰기": [0.0, 0.0, 1.0],
                      "결제 완료 화면 디자인 개선": [0.6, 0.8, 0.0], "쿠폰을 쓰면 배송비까지 할인됨": [0.0, 0.3, 0.954]})
    gh = GitHubTracker("o/r", "tok", FakeHttp({("GET", f"{GH}/issues"): (200, DEMO_ISSUES)}), embedder=e)
    for_bug, for_design = gh.find_similar(bug), gh.find_similar(design)
    assert for_bug.same == [] and [i.key for i in for_bug.related] == ["#4"]     # 낱말은 겹치지만 같은 일은 아니다
    assert [i.key for i in for_design.same] == ["#4"] and for_design.related[0].key == "#4"


def test_find_similar_임베딩이_꺼지면_둘_다_낱말_겹침():
    found = GitHubTracker("o/r", "tok", FakeHttp({("GET", f"{GH}/issues"): (200, DEMO_ISSUES)}),
                          embedder=FakeEmbedder({}, down=True)).find_similar("쿠폰")
    assert ([i.key for i in found.same], [i.key for i in found.related], found.by) == (["#8", "#2"], ["#8", "#2"], "words")


def test_similar_items_는_관련_항목과_같다():
    text = "자동 로그인 이번 배포에 꼭 넣어 주세요"
    e = FakeEmbedder({text: [1.0, 0.0], "로그인 유지(자동 로그인)": [0.66, 0.7513], "쿠폰 여러 장 같이 쓰기": [0.0, 1.0]})
    gh = GitHubTracker("o/r", "tok", FakeHttp({("GET", f"{GH}/issues"): (200, LOGIN_ISSUES)}), embedder=e)
    assert gh.similar_items(text) == gh.find_similar(text).related
    with pytest.raises(TrackerError, match="아직 GitHub만"):
        JiraTracker("SHOP", "https://x.atlassian.net", "a@b", "t", FakeHttp({})).find_similar("쿠폰")


def test_검색은_낱말이_모두_든_것을_먼저_임베딩으로_찾은_것을_뒤에():
    """10/28 S4-1: 모델이 «쿠폰 함께 사용»으로 찾아 0건이었다(낱말이 모두 든 항목만 찾는다). 뜻으로 찾은 #8 을 더한다."""
    e = FakeEmbedder({"쿠폰 함께 사용": [1.0, 0.0], "쿠폰 여러 장 같이 쓰기": [0.9, 0.436],
                      "결제 완료 화면 디자인 개선": [0.0, 1.0], "쿠폰을 쓰면 배송비까지 할인됨": [0.5, 0.866]})
    gh = GitHubTracker("o/r", "tok", FakeHttp({("GET", f"{GH}/issues"): (200, DEMO_ISSUES)}), embedder=e)
    assert [i.key for i in gh.search_items("쿠폰 함께 사용")] == ["#8"]        # #2 는 0.50 < 0.60
    e.vectors.update({"쿠폰": [1.0, 0.0]})
    assert [i.key for i in gh.search_items("쿠폰")] == ["#8", "#2"]            # 낱말로 찾은 순서 그대로, 더할 것 없음


def test_검색은_임베딩이_꺼지면_낱말만():
    gh = GitHubTracker("o/r", "tok", FakeHttp({("GET", f"{GH}/issues"): (200, DEMO_ISSUES)}),
                       embedder=FakeEmbedder({}, down=True))
    assert gh.search_items("쿠폰 함께 사용") == []
    assert [i.key for i in gh.search_items("쿠폰")] == ["#8", "#2"]


def test_make_tracker_는_임베딩을_GitHub_에_넘긴다():
    e = FakeEmbedder({})
    assert make_tracker("github", "o/r", {"GITHUB_TOKEN": "t"}, FakeHttp({}), embedder=e).embedder is e
    assert make_tracker("github", "o/r", {"GITHUB_TOKEN": "t"}, FakeHttp({})).embedder is None


def test_GitHub_열린_PR_목록은_리뷰_대기와_작성_중을_가린다():
    """S3-2(C5 10/26): «리뷰 대기 뭐 있어?»에 이슈 목록만 있어 PR #10 을 없다고 답했다."""
    http = FakeHttp({("GET", f"{GH}/pulls"): (200, [
        {"number": 10, "title": "주문 내역 정렬 옵션", "html_url": "p10", "draft": False},
        {"number": 12, "title": "결제 화면 시안", "html_url": "p12", "draft": True},
    ])})
    gh = GitHubTracker("o/r", "tok", http)
    assert [(i.key, i.title, i.state) for i in gh.list_pulls()] == [("#10", "주문 내역 정렬 옵션", "리뷰 대기"),
                                                                   ("#12", "결제 화면 시안", "작성 중")]
    assert http.calls[0][1] == f"{GH}/pulls?state=open&per_page=10"


def test_PR_목록은_아직_GitHub만():
    with pytest.raises(TrackerError, match="GitHub"):
        NotionTracker("db", "tok", FakeHttp({})).list_pulls()


def test_GitHub_항목_상태에_라벨을_붙인다():
    """«보류» 같은 라벨이 있어야 분류가 «이미 정한 일을 바꾸자는 요청»을 알아본다(S4-1, C5 10/26)."""
    http = FakeHttp({("GET", f"{GH}/issues"): (200, [
        {"number": 8, "title": "쿠폰 여러 장 같이 쓰기", "html_url": "u8", "state": "open",
         "labels": [{"name": "기능"}, {"name": "보류"}]},
        {"number": 3, "title": "상품 사진 확대", "html_url": "u3", "state": "open"},
    ])})
    items = GitHubTracker("o/r", "tok", http).search_items("쿠폰")
    assert items[0].state == "열림 · 기능, 보류"
    assert GitHubTracker("o/r", "tok", http).search_items("상품")[0].state == "열림"


def test_github_create_item_sends_labels():
    http = FakeHttp({("POST", f"{GH}/issues"): (201, {"number": 7, "title": "[회의록] a", "html_url": "u7"})})
    GitHubTracker("o/r", "tok", http).create_item("[회의록] a", "본문", labels=("회의록",))
    assert http.calls[-1][3] == {"title": "[회의록] a", "body": "본문", "labels": ["회의록"]}


def test_github_label_rejected_retries_without():
    answers = iter([(422, {"message": "Validation Failed"}), (201, {"number": 8, "title": "[회의록] a", "html_url": "u8"})])
    calls = []

    def http(method, url, headers, body):
        calls.append(body)
        return next(answers)

    item = GitHubTracker("o/r", "tok", http).create_item("[회의록] a", "본문", labels=("회의록",))
    assert item.key == "#8"
    assert "labels" in calls[0] and "labels" not in calls[1]


def test_other_trackers_accept_labels():
    http = FakeHttp({("POST", "https://slack.com/api/chat.postMessage"): (200, {"ok": True, "ts": "1.2", "channel": "C1"})})
    SlackTracker("C1", "tok", http).create_item("회의록", "본문", labels=("회의록",))


def test_github_does_not_retry_on_server_error():
    calls = []

    def http(method, url, headers, body):
        calls.append(body)
        return 500, None

    with pytest.raises(TrackerError):
        GitHubTracker("o/r", "tok", http).create_item("[회의록] a", "본문", labels=("회의록",))
    assert len(calls) == 1                                                   # 회의록 이슈가 둘 생기지 않게


def test_GitHub_찾기_결과에_본문_앞부분을_한_줄로_붙인다():
    """10/27 직군별 답 품질: 결정 이유(«한 주문에 1장만»)가 본문에만 있어 통역 · 분류가 6번 모두 몰랐다."""
    long = "쿠폰 두 장을 같이 쓰고 싶다는 요청.\n\n10/20 회의에서 «한 주문에 1장만»으로 정했다. " + "가" * 300
    http = FakeHttp({("GET", f"{GH}/issues"): (200, [
        {"number": 8, "title": "쿠폰 여러 장", "html_url": "u8", "state": "open", "body": long},
        {"number": 2, "title": "쿠폰 배송비", "html_url": "u2", "state": "closed", "body": None},
    ])})
    gh = GitHubTracker("o/r", "tok", http)
    first, second = gh.search_items("쿠폰")
    assert first.note.startswith("쿠폰 두 장을 같이 쓰고 싶다는 요청. 10/20 회의에서 «한 주문에 1장만»으로 정했다.")
    assert "\n" not in first.note and len(first.note) <= 161 and first.note.endswith("…")
    assert second.note == ""
    assert gh.similar_items("쿠폰 여러 장")[0].note == first.note
