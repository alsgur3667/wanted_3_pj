"""컨플루언스 연결: 스페이스의 페이지가 기록, 페이지 댓글이 댓글. Jira 와 같은 아틀라시안 계정을 쓴다."""

from __future__ import annotations

import base64
import urllib.parse

import pytest

from agent_host.trackers import (CREDENTIAL_FIELDS, ENV_KEYS, KINDS, ConfluenceTracker, TrackerError, configured,
                                 make_tracker)
from test_trackers import FakeHttp

SITE = "https://team.atlassian.net"
API = f"{SITE}/wiki/rest/api"


def test_페이지_만들기_댓글_최근_페이지():
    http = FakeHttp({
        ("GET", f"{API}/content/search"): (200, {"results": [
            {"id": "11", "title": "주간 회의록", "_links": {"webui": "/spaces/SHOP/pages/11"}},
        ]}),
        ("POST", f"{API}/content"): (200, {"id": "12", "title": "쿠폰 오류", "_links": {"webui": "/spaces/SHOP/pages/12"}}),
    })
    wiki = ConfluenceTracker("shop", SITE + "/", "me@x.com", "tok", http)
    assert wiki.target == "SHOP"
    assert [(i.key, i.title, i.url) for i in wiki.list_items()] == [("11", "주간 회의록", f"{SITE}/wiki/spaces/SHOP/pages/11")]
    assert 'space = "SHOP" and type = page' in urllib.parse.unquote(http.calls[0][1])

    made = wiki.create_item("쿠폰 오류", "첫 줄\n<둘째> 줄")
    assert (made.key, made.url) == ("12", f"{SITE}/wiki/spaces/SHOP/pages/12")
    page = http.calls[-1][3]
    assert page["type"] == "page" and page["space"] == {"key": "SHOP"} and page["title"] == "쿠폰 오류"
    assert page["body"]["storage"]["representation"] == "storage"
    assert page["body"]["storage"]["value"] == "<p>첫 줄</p><p>&lt;둘째&gt; 줄</p>"   # 글은 HTML 로 이스케이프

    wiki.comment("11", "진행 보고")
    comment = http.calls[-1][3]
    assert comment["type"] == "comment" and comment["container"] == {"id": "11", "type": "page"}
    auth = http.calls[-1][2]["Authorization"]
    assert auth == "Basic " + base64.b64encode(b"me@x.com:tok").decode()


def test_페이지_번호가_아니면_댓글을_달지_않는다():
    wiki = ConfluenceTracker("SHOP", SITE, "e", "t", FakeHttp({}))
    with pytest.raises(TrackerError, match="페이지 ID"):
        wiki.comment("abc", "x")


def test_종류_입력칸_토큰_확인():
    assert KINDS["confluence"] == "Confluence"
    assert ENV_KEYS["confluence"] == ENV_KEYS["jira"]          # 같은 아틀라시안 계정
    keys = {f["key"]: f for f in CREDENTIAL_FIELDS["confluence"]}
    assert keys["JIRA_API_TOKEN"]["secret"] is True and keys["JIRA_BASE_URL"]["secret"] is False
    env = {"JIRA_BASE_URL": SITE, "JIRA_EMAIL": "e", "JIRA_API_TOKEN": "t"}
    assert configured(env)["confluence"] is True
    assert isinstance(make_tracker("confluence", "shop", env, FakeHttp({})), ConfluenceTracker)
    with pytest.raises(TrackerError, match="JIRA_API_TOKEN"):
        make_tracker("confluence", "shop", {"JIRA_BASE_URL": SITE, "JIRA_EMAIL": "e"})


def test_모든_도구에_입력칸이_있다():
    assert set(CREDENTIAL_FIELDS) == set(ENV_KEYS)
    for kind, fields in CREDENTIAL_FIELDS.items():
        assert [f["key"] for f in fields] == ENV_KEYS[kind]
        assert all(f["label"] for f in fields)
