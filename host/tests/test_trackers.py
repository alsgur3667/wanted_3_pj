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
    """글 → 벡터 표. down 이면 서버가 꺼진 것처럼 EmbedUnavailable."""

    def __init__(self, vectors: dict, min_score: float = 0.70, down: bool = False):
        self.vectors, self.min_score, self.down, self.calls = vectors, min_score, down, []

    def embed(self, texts):
        from agent_host.embed import EmbedUnavailable

        self.calls.append(list(texts))
        if self.down:
            raise EmbedUnavailable("꺼짐")
        return [self.vectors[t] for t in texts]


SIMILAR_ISSUES = [
    {"number": 3, "title": "상품 상세 이미지를 눌러서 확대하고 싶음", "html_url": "u3", "state": "open", "body": ""},
    {"number": 8, "title": "쿠폰 여러 장 같이 쓰기", "html_url": "u8", "state": "open", "body": "할인 순서"},
    {"number": 2, "title": "쿠폰을 쓰면 배송비까지 할인됨", "html_url": "u2", "state": "closed", "body": ""},
]


def test_GitHub_비슷한_항목은_임베딩으로_찾은_것을_먼저_낱말_겹침을_뒤에():
    """A 정책(10/29): 같은 일인지는 사람이 승인 카드에서 정한다. 비슷한 이슈는 놓치지 않게 임베딩(0.70 이상)과
    낱말 겹침을 합쳐 보인다. «사진을 크게 보고 싶어요»는 #3 과 낱말이 안 겹친다."""
    text = "사진 크게 쿠폰 같이"
    e = FakeEmbedder({text: [1.0, 0.0], "상품 상세 이미지를 눌러서 확대하고 싶음": [0.8, 0.6],
                      "쿠폰 여러 장 같이 쓰기": [0.0, 1.0], "쿠폰을 쓰면 배송비까지 할인됨": [0.0, 1.0]})
    gh = GitHubTracker("o/r", "tok", FakeHttp({("GET", f"{GH}/issues"): (200, SIMILAR_ISSUES)}), embedder=e)
    # #3 은 임베딩(0.80)으로만, #8 은 낱말 «쿠폰 · 같이»로만 찾는다. #2 는 둘 다 아님(낱말 하나 · 점수 0)
    assert [i.key for i in gh.similar_items(text)] == ["#3", "#8"]
    assert [i.key for i in gh.similar_items(text, limit=1)] == ["#3"]
    assert e.calls[0][1:] == [i["title"] for i in SIMILAR_ISSUES]          # 이슈 쪽은 제목만


def test_GitHub_임베딩_서버가_꺼져_있으면_낱말_겹침만():
    gh = GitHubTracker("o/r", "tok", FakeHttp({("GET", f"{GH}/issues"): (200, SIMILAR_ISSUES)}),
                       embedder=FakeEmbedder({}, down=True))
    assert [i.key for i in gh.similar_items("쿠폰")] == ["#8", "#2"]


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


def test_GitHub_찾기는_찾은_이슈를_가리키는_진행_보고도_붙인다():
    """«쿠폰 결제»로 찾으면 #27 만 맞는다. #27 을 가리키는 진행 보고(본문에 «결제»가 없음)도 함께 보여야
    «언제 고쳐져요?»에 보고를 근거로 답한다(11/02 시연 10번)."""
    http = FakeHttp({("GET", f"{GH}/issues"): (200, [
        {"number": 43, "title": "진행 보고 — 현우 11/02", "html_url": "u43", "state": "open",
         "body": "쿠폰 금액 버그를 고친 코드 변경을 올렸습니다. 개발 메모: 관련 이슈 #27"},
        {"number": 42, "title": "진행 보고 — 현우 11/02", "html_url": "u42", "state": "open",
         "body": "오늘 원인을 찾았습니다. 내일 수정할 예정입니다. 개발 메모: 관련 이슈 #27"},
        {"number": 41, "title": "진행 보고 — 현우 11/01", "html_url": "u41", "state": "open", "body": "로그인 화면을 고쳤습니다 #270"},
        {"number": 30, "title": "현우가 배포 공지를 올린다", "html_url": "u30", "state": "open", "body": "확인: 회의록 #27"},
        {"number": 27, "title": "결제 페이지에서 쿠폰 적용 후 금액이 이상함", "html_url": "u27", "state": "open", "body": "쿠폰 결제"},
    ])})
    gh = GitHubTracker("o/r", "tok", http)
    assert [i.key for i in gh.search_items("쿠폰 결제")] == ["#27", "#43", "#42"]   # 진행 보고만 붙인다(#30 · #41 아님)


def test_GitHub_찾기는_낱말이_든_진행_보고도_붙인다():
    http = FakeHttp({("GET", f"{GH}/issues"): (200, [
        {"number": 42, "title": "진행 보고 — 현우 11/02", "html_url": "u42", "state": "open", "body": "쿠폰 버그 원인을 찾았다"},
        {"number": 27, "title": "결제 금액이 이상함", "html_url": "u27", "state": "open", "body": "쿠폰 결제"},
    ])})
    assert [i.key for i in GitHubTracker("o/r", "tok", http).search_items("쿠폰 결제")] == ["#27", "#42"]


def test_GitHub_에_쓸_때는_등록한_문제를_이슈로_되돌린다():
    """비개발자 대화에서 모델이 «등록한 문제»를 제목에 그대로 썼다(11/02 #40). 개발자 GitHub 에는 «이슈»로 남긴다."""
    http = FakeHttp({("POST", f"{GH}/issues"): (201, {"number": 5, "title": "x", "html_url": "u5"})})
    gh = GitHubTracker("o/r", "tok", http)
    gh.create_item("503 버그 등록한 문제에 캡처를 붙인다", "관련 등록한 문제: #27")
    gh.comment("#5", "등록한 문제 #27 확인")
    sent = [c[3] for c in http.calls]
    assert sent[0] == {"title": "503 버그 이슈에 캡처를 붙인다", "body": "관련 이슈: #27"}
    assert sent[1] == {"body": "이슈 #27 확인"}


def test_GitHub_목록은_PR을_빼고도_달라는_개수만큼():
    """«5개»를 달라면 GitHub 가 PR 까지 섞어 5개를 주고 PR 을 빼서 4개가 됐다(11/02 시연: 열린 이슈 #3 · #4 빠짐)."""
    rows = [{"number": n, "title": f"이슈 {n}", "html_url": f"u{n}"} for n in (20, 8, 6, 5, 4, 3)]
    rows.insert(1, {"number": 10, "title": "PR", "html_url": "u10", "pull_request": {}})
    http = FakeHttp({("GET", f"{GH}/issues"): (200, rows)})
    items = GitHubTracker("o/r", "tok", http).list_items(5)
    assert [i.key for i in items] == ["#20", "#8", "#6", "#5", "#4"]
    assert "per_page=100" in http.calls[0][1]


def test_GitHub_목록의_진행_보고에는_내용이_붙는다():
    """목록 보기로 «언제 고쳐져요?»에 답할 때도 진행 보고의 내용(«내일 고칠 예정»)을 보게(11/02 시연 10번, Qwen)."""
    http = FakeHttp({("GET", f"{GH}/issues"): (200, [
        {"number": 74, "title": "진행 보고 — 현우 11/02", "html_url": "u74", "body": "원인을 찾았습니다. 내일 고칠 예정입니다."},
        {"number": 69, "title": "쿠폰 적용 시 금액 이상", "html_url": "u69", "body": "## 현상\n긴 본문"},
    ])})
    items = GitHubTracker("o/r", "tok", http).list_items(5)
    assert items[0].note.startswith("원인을 찾았습니다") and items[1].note == ""


def test_GitHub_마일스톤_목록과_이슈는_PR을_뺀다():
    http = FakeHttp({
        ("GET", f"{GH}/milestones?state=open&per_page=50"): (200, [
            {"number": 1, "title": "v1.0 결제 개선", "description": "설명", "due_on": "2026-11-10T12:00:00Z",
             "html_url": "m1", "open_issues": 9, "closed_issues": 9},
        ]),
        ("GET", f"{GH}/issues?milestone=1&state=all&per_page=100"): (200, [
            {"number": 7, "title": "쿠폰", "body": "본문", "state": "open", "labels": [{"name": "우선 1"}],
             "assignee": {"login": "hyunwoo"}, "html_url": "u7"},
            {"number": 8, "title": "PR", "state": "open", "labels": [], "html_url": "u8", "pull_request": {}},
            {"number": 9, "title": "끝난 일", "body": None, "state": "closed", "labels": [], "assignee": None,
             "html_url": "u9"},
        ]),
        ("GET", f"{GH}/issues?milestone=none&state=open&per_page=100"): (200, [
            {"number": 10, "title": "미정", "body": "", "state": "open", "labels": [], "assignee": None,
             "html_url": "u10"},
            {"number": 11, "title": "PR", "state": "open", "labels": [], "html_url": "u11", "pull_request": {}},
        ]),
    })
    gh = GitHubTracker("o/r", "tok", http)
    assert gh.list_milestones() == [{"number": 1, "title": "v1.0 결제 개선", "description": "설명",
                                     "due_on": "2026-11-10T12:00:00Z", "url": "m1"}]
    issues = gh.milestone_issues(1)
    assert [i["number"] for i in issues] == [7, 9]
    assert issues[0] == {"number": 7, "title": "쿠폰", "body": "본문", "state": "open", "labels": ["우선 1"],
                         "assignee": "hyunwoo", "url": "u7"}
    assert issues[1]["assignee"] is None and issues[1]["state"] == "closed" and issues[1]["body"] == ""
    assert [i["number"] for i in gh.open_issues_without_milestone()] == [10]


def test_GitHub_마일스톤_만들기와_고치기_요청_모양():
    http = FakeHttp({
        ("POST", f"{GH}/milestones"): (201, {"number": 3, "title": "결제 개선", "description": "",
                                             "due_on": "2026-11-10T12:00:00Z", "html_url": "m3"}),
        ("PATCH", f"{GH}/milestones/3"): (200, {"number": 3, "title": "결제 개선", "description": "",
                                                "due_on": None, "html_url": "m3"}),
        ("PATCH", f"{GH}/issues/14"): (200, {}),
    })
    gh = GitHubTracker("o/r", "tok", http)
    made = gh.create_milestone("결제 개선", "2026-11-10", "")
    assert http.calls[-1][:2] == ("POST", f"{GH}/milestones")
    assert http.calls[-1][3] == {"title": "결제 개선", "due_on": "2026-11-10T12:00:00Z", "description": ""}
    assert made["number"] == 3 and made["url"] == "m3"
    gh.update_milestone(3, "결제 개선", None, "")
    assert http.calls[-1][:2] == ("PATCH", f"{GH}/milestones/3")
    assert http.calls[-1][3] == {"title": "결제 개선", "due_on": None, "description": ""}
    assert gh.set_milestone(14, 3) is None
    assert http.calls[-1][:2] == ("PATCH", f"{GH}/issues/14")
    assert http.calls[-1][3] == {"milestone": 3}


def test_GitHub_우선_라벨은_바꿔_단다():
    http = FakeHttp({("PUT", f"{GH}/issues/14/labels"): (200, [])})
    gh = GitHubTracker("o/r", "tok", http)
    gh.set_priority(14, ["bug", "우선 3"], 1)
    assert http.calls[-1][:2] == ("PUT", f"{GH}/issues/14/labels")
    assert http.calls[-1][3] == {"labels": ["bug", "우선 1"]}
    gh.set_priority(14, ["bug", "우선 3", "우선 2"], None)
    assert http.calls[-1][3] == {"labels": ["bug"]}
