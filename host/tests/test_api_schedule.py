"""홈 일정 경로: 역할별 읽기, 비개발자 이름 고치기, 권한, 오류 전달."""

from __future__ import annotations

import asyncio
import json

from agent_host.llm import TurnEnd
from agent_host.schedule_service import ScheduleService
from tests.test_api import H, as_, make_client, shop
from tests.test_trackers import FakeHttp

GH = "https://api.github.com/repos/o/r"
MILESTONE = {"number": 1, "title": "v1.2 결제 개선", "description": "", "due_on": "2026-11-20T12:00:00Z",
             "html_url": "m1"}
ISSUE = {"number": 7, "title": "카드 결제 오류", "state": "open", "labels": [], "assignee": None,
         "html_url": "i7", "body": ""}


def routes(extra: dict | None = None) -> dict:
    """기본 응답 위에 extra를 덮어쓴다."""
    base = {
        ("GET", f"{GH}/milestones"): (200, [MILESTONE]),
        ("PATCH", f"{GH}/milestones/1"): (200, MILESTONE),
        ("POST", f"{GH}/milestones"): (201, MILESTONE),
        ("GET", f"{GH}/issues"): (200, [ISSUE]),
    }
    return {**base, **(extra or {})}


def setup(tmp_path, http, connect=True):
    client, _ = make_client(tmp_path, http=http, env={"GITHUB_TOKEN": "t"})
    project = shop(client)
    if connect:
        done = client.put(f"/projects/{project['id']}/connection", headers=as_("hyunwoo"),
                          json={"tracker": "github", "target": "o/r"})
        assert done.status_code == 200
    return client, f"/projects/{project['id']}/schedule"


def test_일정_읽기는_역할별로_다르다(tmp_path):
    client, url = setup(tmp_path, FakeHttp(routes()))
    dev = client.get(url, headers=as_("hyunwoo")).json()
    plain = client.get(url, headers=as_("jisoo")).json()
    assert dev["milestones"][0]["title"] == "v1.2 결제 개선"
    assert plain["milestones"][0]["title"] == "결제 개선"
    assert "status" in plain["milestones"][0] and "url" not in plain["milestones"][0]


def test_저장소가_없으면_안내_문구(tmp_path):
    client, url = setup(tmp_path, FakeHttp(routes()), connect=False)
    data = client.get(url, headers=as_("hyunwoo")).json()
    assert data == {"milestones": [], "plain_pending": False,
                    "message": "개발자가 GitHub 저장소를 연결하면 일정이 여기에 보입니다."}


def test_비개발자가_고치면_버전_번호가_남는다(tmp_path):
    http = FakeHttp(routes())
    client, url = setup(tmp_path, http)
    done = client.put(f"{url}/1", headers=as_("jisoo"), json={"title": "결제 고치기", "due_on": "2026-11-25"})
    assert done.status_code == 200
    method, _, _, body = http.calls[-1]
    assert method == "PATCH" and body["title"] == "v1.2 결제 고치기"
    assert body["due_on"] == "2026-11-25T12:00:00Z"
    client.put(f"{url}/1", headers=as_("hyunwoo"), json={"title": "v1.3 새 이름"})
    assert http.calls[-1][3]["title"] == "v1.3 새 이름"


def test_일정_만들기는_201이고_빈_제목은_422(tmp_path):
    client, url = setup(tmp_path, FakeHttp(routes()))
    assert client.post(url, headers=as_("hyunwoo"), json={"title": "새 일정", "due_on": None}).status_code == 201
    assert client.post(url, headers=as_("hyunwoo"), json={"title": "  "}).status_code == 422
    assert client.put(f"{url}/1", headers=as_("hyunwoo"), json={"title": ""}).status_code == 422


def test_구성원이_아니면_403(tmp_path):
    client, url = setup(tmp_path, FakeHttp(routes()))
    booking = next(p for p in client.get("/projects", headers=as_("hyunwoo")).json() if p["name"] == "사내 예약 시스템")
    other = f"/projects/{booking['id']}/schedule"
    assert client.get(other, headers=as_("jisoo")).status_code == 403
    assert client.post(other, headers=as_("jisoo"), json={"title": "x"}).status_code == 403
    assert client.put(f"{other}/1/order", headers=as_("jisoo"), json={"issue_numbers": []}).status_code == 403
    assert client.get(url, headers=H).status_code == 401


def test_순서_정하기_잘못된_번호는_422(tmp_path):
    client, url = setup(tmp_path, FakeHttp(routes()))
    bad = client.put(f"{url}/1/order", headers=as_("hyunwoo"), json={"issue_numbers": [999]})
    assert bad.status_code == 422


def test_순서_정하기_맞는_번호는_라벨을_남긴다(tmp_path):
    http = FakeHttp(routes({("PUT", f"{GH}/issues/7/labels"): (200, [])}))
    client, url = setup(tmp_path, http)
    done = client.put(f"{url}/1/order", headers=as_("hyunwoo"), json={"issue_numbers": [7]})
    assert done.status_code == 200
    assert http.calls[-1][3] == {"labels": ["우선 1"]}


def test_GitHub_오류는_502와_메시지(tmp_path):
    http = FakeHttp(routes({("POST", f"{GH}/milestones"): (403, None)}))
    client, url = setup(tmp_path, http)
    failed = client.post(url, headers=as_("hyunwoo"), json={"title": "새 일정"})
    assert failed.status_code == 502 and "권한" in failed.json()["detail"]


def test_읽기_오류는_메시지와_error(tmp_path):
    http = FakeHttp(routes({("GET", f"{GH}/milestones"): (401, None)}))
    client, url = setup(tmp_path, http)
    data = client.get(url, headers=as_("hyunwoo")).json()
    assert data["error"] is True and data["milestones"] == [] and "토큰" in data["message"]


def test_할_일_넣기와_후보(tmp_path):
    http = FakeHttp(routes({("PATCH", f"{GH}/issues/7"): (200, {})}))
    client, url = setup(tmp_path, http)
    assert client.get(f"{url}/candidates", headers=as_("hyunwoo")).json() == [{"number": 7, "title": "카드 결제 오류"}]
    assert client.post(f"{url}/1/items", headers=as_("hyunwoo"), json={"issue_numbers": [7]}).status_code == 200
    assert http.calls[-1][3] == {"milestone": 1}


def test_순서_제안_경로는_제안을_돌려주고_GitHub는_루프_밖에서_읽는다(tmp_path):
    on_loop = []

    class Http(FakeHttp):
        def __call__(self, method, url, headers, body):
            try:
                asyncio.get_running_loop()
                on_loop.append(url)   # 이벤트 루프 위에서 불린 GitHub 호출
            except RuntimeError:
                pass
            return super().__call__(method, url, headers, body)

    client, _ = make_client(tmp_path, http=Http(routes()), env={"GITHUB_TOKEN": "t"},
                            script=[TurnEnd(json.dumps([{"number": 7, "reason": "마감이 가까워요"}]))])
    project = shop(client)
    client.put(f"/projects/{project['id']}/connection", headers=as_("hyunwoo"),
               json={"tracker": "github", "target": "o/r"})
    on_loop.clear()
    done = client.post(f"/projects/{project['id']}/schedule/1/order/suggest", headers=as_("hyunwoo"))
    assert done.json() == {"ok": True, "items": [{"number": 7, "title": "카드 결제 오류", "reason": "마감이 가까워요"}]}
    assert on_loop == []


def test_제목만_보낸_고치기는_마감일과_설명을_그대로_둔다(tmp_path):
    current = {**MILESTONE, "description": "원래 설명"}
    http = FakeHttp(routes({("GET", f"{GH}/milestones"): (200, [current])}))
    client, url = setup(tmp_path, http)
    assert client.put(f"{url}/1", headers=as_("hyunwoo"), json={"title": "v1.2 새 이름"}).status_code == 200
    body = http.calls[-1][3]
    assert body["due_on"] == "2026-11-20T12:00:00Z" and body["description"] == "원래 설명"
    client.put(f"{url}/1", headers=as_("hyunwoo"), json={"title": "v1.2 새 이름", "due_on": None})
    assert http.calls[-1][3]["due_on"] is None   # 보낸 null은 마감일을 지운다


def test_비개발자_후보는_쉬운_제목(tmp_path):
    issue = {**ISSUE, "number": 12, "title": "#12 PR 리뷰 대기 로그인"}
    client, url = setup(tmp_path, FakeHttp(routes({("GET", f"{GH}/issues"): (200, [issue])})))
    title = client.get(f"{url}/candidates", headers=as_("jisoo")).json()[0]["title"]
    assert "#" not in title and "PR" not in title


def test_비개발자_읽기는_쉬운_제목_채우기를_한_번만_시작한다(tmp_path, monkeypatch):
    started = []

    async def slow_fill(self, repo, issues):
        started.append((repo, [i["number"] for i in issues]))
        await asyncio.sleep(3600)

    monkeypatch.setattr(ScheduleService, "fill_plain_titles", slow_fill)
    client, url = setup(tmp_path, FakeHttp(routes()))
    with client:   # 요청 사이에 이벤트 루프가 이어져야 실행 중인 채우기가 남는다
        assert client.get(url, headers=as_("jisoo")).json()["plain_pending"] is True
        client.get(url, headers=as_("jisoo"))
        client.get(url, headers=as_("hyunwoo"))
    assert started == [("o/r", [7])]


def test_저장소가_없을_때_쓰기는_422와_안내(tmp_path):
    client, url = setup(tmp_path, FakeHttp(routes()), connect=False)
    failed = client.post(url, headers=as_("hyunwoo"), json={"title": "새 일정"})
    assert failed.status_code == 422 and "GitHub 저장소" in failed.json()["detail"]


def test_비개발자가_없는_일정을_고치면_404(tmp_path):
    client, url = setup(tmp_path, FakeHttp(routes()))
    assert client.put(f"{url}/99", headers=as_("jisoo"), json={"title": "x"}).status_code == 404


def test_개발자가_세_칸을_모두_보내면_그대로_저장한다(tmp_path):
    http = FakeHttp(routes())
    client, url = setup(tmp_path, http)
    done = client.put(f"{url}/1", headers=as_("hyunwoo"),
                      json={"title": "v1.3 새 이름", "due_on": "2026-12-01", "description": "새 설명"})
    assert done.status_code == 200
    assert http.calls[-1][3] == {"title": "v1.3 새 이름", "due_on": "2026-12-01T12:00:00Z", "description": "새 설명"}


def test_비개발자가_보이는_이름_그대로_저장하면_GitHub_이름을_바꾸지_않는다(tmp_path):
    # 이름 전체가 버전 번호인 일정: 비개발자에게는 "이름이 아직 없는 일정"으로 보인다
    current = {**MILESTONE, "title": "v1.2", "description": ""}
    http = FakeHttp(routes({("GET", f"{GH}/milestones"): (200, [current])}))
    client, url = setup(tmp_path, http)
    shown = client.get(url, headers=as_("jisoo")).json()["milestones"][0]["title"]
    assert shown == "이름이 아직 없는 일정"
    assert client.put(f"{url}/1", headers=as_("jisoo"), json={"title": shown}).status_code == 200
    assert http.calls[-1][3]["title"] == "v1.2"
    # 설명 첫 줄을 이름으로 보는 경우도 같다
    current.update(title="v2.0", description="첫 공개 준비\n둘째 줄")
    assert client.put(f"{url}/1", headers=as_("jisoo"), json={"title": "첫 공개 준비"}).status_code == 200
    assert http.calls[-1][3]["title"] == "v2.0"


def test_비개발자가_숫자로_시작하는_이름을_고쳐도_그대로_쓴다(tmp_path):
    current = {**MILESTONE, "title": "11월 출시"}
    http = FakeHttp(routes({("GET", f"{GH}/milestones"): (200, [current])}))
    client, url = setup(tmp_path, http)
    assert client.get(url, headers=as_("jisoo")).json()["milestones"][0]["title"] == "11월 출시"
    assert client.put(f"{url}/1", headers=as_("jisoo"), json={"title": "12월 출시"}).status_code == 200
    assert http.calls[-1][3]["title"] == "12월 출시"


def test_비개발자가_정리된_이름_그대로_저장하면_GitHub_이름을_바꾸지_않는다(tmp_path):
    current = {**MILESTONE, "title": "v1.2 결제 v1.3 #14 핫픽스 마무리"}
    http = FakeHttp(routes({("GET", f"{GH}/milestones"): (200, [current])}))
    client, url = setup(tmp_path, http)
    shown = client.get(url, headers=as_("jisoo")).json()["milestones"][0]["title"]
    assert shown == "결제 마무리"
    assert client.put(f"{url}/1", headers=as_("jisoo"), json={"title": shown}).status_code == 200
    assert http.calls[-1][3]["title"] == "v1.2 결제 v1.3 #14 핫픽스 마무리"


def test_비개발자가_마감일에_null을_보내면_지운다(tmp_path):
    http = FakeHttp(routes())
    client, url = setup(tmp_path, http)
    assert client.put(f"{url}/1", headers=as_("jisoo"), json={"title": "결제 개선", "due_on": None}).status_code == 200
    body = http.calls[-1][3]
    assert body["due_on"] is None and body["title"] == "v1.2 결제 개선"
