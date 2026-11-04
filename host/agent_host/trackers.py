"""작업 도구 연결(어댑터): GitHub Issues · Jira Cloud · Notion 데이터베이스 · Confluence 스페이스 · Slack 채널.

매니저와 직원은 «항목 보기 · 만들기 · 댓글 달기» 세 동작만 안다. 어디에 쓰는지는 사람마다 고른
연결(tracker)이 정한다. Slack은 보관소가 아니라 대화 도구라서, 항목 = 채널 메시지, 댓글 = 스레드 답글이다.
Confluence는 문서 위키라서 항목 = 스페이스의 페이지, 댓글 = 페이지 댓글이다.
토큰은 host/.env 나 앱 설정(윈도우 자격 증명 관리자, credentials.py)에만 두고 DB · 화면에 내보내지 않는다.
HTTP는 함수 하나(`http`)로 모아 시험에서 가짜로 바꾼다.
"""

from __future__ import annotations

import base64
import html
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from agent_host.embed import EmbedUnavailable, cosine
from agent_host.plainwords import dev_issue
from agent_host.schedule import priority_of

# 진행 보고(send_progress_report)가 작업 도구에 남기는 항목의 제목 앞부분. 찾기가 진행 보고를 알아보는 데 쓴다
REPORT_TITLE = "진행 보고"

KINDS = {"none": "연결 안 함", "github": "GitHub", "jira": "Jira", "notion": "Notion", "confluence": "Confluence",
         "slack": "Slack"}
TARGET_HINTS = {
    "github": "저장소 owner/name",
    "jira": "프로젝트 키(예: SHOP)",
    "notion": "데이터베이스 주소(링크 복사)나 ID. 비워 두면 목록에서 골라요",
    "confluence": "스페이스 키(예: SHOP)",
    "slack": "채널 ID(예: C0123ABCD, 채널 정보 맨 아래)",
}
NOTION_VERSION = "2022-06-28"
NOTION_TEXT_LIMIT = 2000  # Notion 글 조각 하나의 최대 길이

Http = Callable[[str, str, dict, object], tuple[int, object]]


class TrackerError(Exception):
    """보관소에 읽거나 쓰지 못했다. 메시지는 사용자에게 그대로 보인다. status 는 HTTP 응답 코드(있으면)."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Item:
    key: str  # GitHub #12 · Notion 페이지 ID · Jira SHOP-3
    title: str
    url: str
    state: str = ""
    note: str = ""  # 본문 앞부분 한 줄(GitHub 찾기). 결정 이유가 본문에만 있어 통역 · 분류가 몰랐다(10/27)


def urllib_http(method: str, url: str, headers: dict, body=None, timeout: float = 15) -> tuple[int, object]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(url, data=data, method=method,
                                     headers={**headers, **({"Content-Type": "application/json"} if data else {})})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
            return response.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"null")
        except ValueError:
            return e.code, None
    except (urllib.error.URLError, TimeoutError) as e:
        raise TrackerError(f"연결하지 못했다: {e}") from e


class _Base:
    name = ""

    def __init__(self, target: str, http: Http):
        self.target, self.http = target, http

    def _call(self, method: str, url: str, body=None) -> object:
        status, data = self.http(method, url, self._headers(), body)
        if status < 400:
            return data
        reason = {401: "토큰이 틀렸거나 만료됐다", 403: "토큰에 권한이 없다(읽기 · 쓰기 권한을 확인한다)",
                  404: f"대상을 찾지 못했다: {self.target}"}.get(status, f"응답 {status}")
        raise TrackerError(f"{self.name}: {reason}", status)

    def _headers(self) -> dict:
        raise NotImplementedError

    def search_items(self, query: str, limit: int = 10) -> list[Item]:
        raise TrackerError(f"{self.name}: 찾기는 아직 GitHub만 된다")

    def similar_items(self, text: str, limit: int = 3) -> list[Item]:
        raise TrackerError(f"{self.name}: 찾기는 아직 GitHub만 된다")

    def list_pulls(self, limit: int = 10) -> list[Item]:
        raise TrackerError(f"{self.name}: PR 보기는 아직 GitHub만 된다")


class GitHubTracker(_Base):
    name = "GitHub"
    API = "https://api.github.com"

    def __init__(self, repo: str, token: str, http: Http = urllib_http, embedder=None):
        super().__init__(repo, http)
        self.token = token
        self.embedder = embedder   # 있으면 비슷한 항목을 뜻으로도 찾는다(embed.py). 없거나 꺼져 있으면 낱말 겹침만

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28"}

    def where(self) -> str:
        return f"GitHub 저장소 {self.target}"

    def list_items(self, limit: int = 10) -> list[Item]:
        """열린 이슈(PR 빼고) limit 개. GitHub 는 PR 도 이슈로 세어 주므로 넉넉히 받아 거른 뒤 자른다(11/02: 5개를 달라면
        PR 이 섞여 4개가 됐다). 진행 보고에는 본문 앞부분을 붙인다 — 목록만 보고도 «내일 고칠 예정»을 알게."""
        data = self._call("GET", f"{self.API}/repos/{self.target}/issues?state=open&per_page=100")
        return [Item(f"#{i['number']}", i["title"], i["html_url"], "열림",
                     _note(i.get("body")) if str(i.get("title", "")).startswith(REPORT_TITLE) else "")
                for i in data if "pull_request" not in i][:limit]

    def list_pulls(self, limit: int = 10) -> list[Item]:
        """열린 PR. 초안(draft)은 «작성 중», 나머지는 «리뷰 대기»."""
        data = self._call("GET", f"{self.API}/repos/{self.target}/pulls?state=open&per_page={limit}")
        return [Item(f"#{p['number']}", p["title"], p["html_url"], "작성 중" if p.get("draft") else "리뷰 대기")
                for p in data]

    def search_items(self, query: str, limit: int = 10) -> list[Item]:
        """닫힌 이슈 · PR까지 낱말로 찾는다. 낱말이 모두 제목이나 본문에 들어 있는 것만.
        뒤에 진행 보고를 붙인다: 찾은 이슈 번호를 가리키거나 낱말이 하나라도 든 것(최근 것부터 3개). 진행 보고는 «쿠폰 결제» 같은
        낱말이 다 들어 있지 않아 빠지기 쉽다 — «언제 고쳐져요?»에 보고를 근거로 답하려면 함께 보여야 한다(11/02 시연)."""
        words = query.split()
        if not words:
            raise TrackerError("GitHub: 찾을 낱말이 비어 있다")
        recent = self._recent()
        hits = [i for i in recent if all(w in _github_text(i) for w in words)][:limit]
        refs = [re.compile(rf"#{i['number']}(?!\d)") for i in hits]
        reports = [i for i in recent if i not in hits and str(i.get("title", "")).startswith(REPORT_TITLE)
                   and (any(r.search(i.get("body") or "") for r in refs) or any(w in _github_text(i) for w in words))]
        return [_github_item(i) for i in hits + reports[:3]]

    def similar_items(self, text: str, limit: int = 3) -> list[Item]:
        """지금 말 · 새로 만들 항목과 비슷한 것. 승인 카드 · 되묻기 · 분류(보류된 결정 알아보기)에 보인다.
        임베딩이 있으면 이슈 제목과의 유사도가 기준값 이상인 것을 먼저, 그 뒤에 낱말 겹침을 더한다.
        같은 일인지는 사람이 카드에서 정하므로 놓치지 않는 쪽으로 고른다(10/29 #151)."""
        if not text.strip():
            return []
        recent = self._recent()
        found: list[dict] = []
        if self.embedder is not None:
            try:
                found = _closest(self.embedder, text, recent)
            except EmbedUnavailable:
                found = []
        found += [i for i in _word_hits(text, recent) if i not in found]
        return [_github_item(i) for i in found[:limit]]

    def _recent(self) -> list[dict]:
        """최근 100개(닫힌 것 · PR 포함). GitHub 검색 API는 한국어를 띄어쓰기 단위로만 맞춰 «쿠폰»으로 «쿠폰을»을 못 찾아 직접 맞춘다."""
        return self._call("GET", f"{self.API}/repos/{self.target}/issues?state=all&per_page=100")

    def create_item(self, title: str, body: str, labels: tuple[str, ...] = ()) -> Item:
        url = f"{self.API}/repos/{self.target}/issues"
        # 개발자가 보는 곳이라 비개발자용 말(«등록한 문제»)을 «이슈»로 되돌린다(11/02 시연: 회의 할 일 제목에 남았다)
        title, body = dev_issue(title), dev_issue(body)
        if labels:
            try:
                i = self._call("POST", url, {"title": title, "body": body, "labels": list(labels)})
                return Item(f"#{i['number']}", i["title"], i["html_url"], "열림")
            except TrackerError as e:
                if e.status != 422:   # 시간 초과 · 5xx 는 이미 만들어졌을 수 있어 다시 만들지 않는다
                    raise
                # 라벨을 붙일 수 없으면(422) 라벨 없이 남긴다(회의록이 안 남는 것보다 낫다)
        i = self._call("POST", url, {"title": title, "body": body})
        return Item(f"#{i['number']}", i["title"], i["html_url"], "열림")

    def comment(self, ref: str, body: str) -> str:
        number = ref.strip().lstrip("#")
        if not number.isdigit():
            raise TrackerError(f"GitHub 이슈 번호가 아니다: {ref}")
        return self._call("POST", f"{self.API}/repos/{self.target}/issues/{number}/comments",
                          {"body": dev_issue(body)})["html_url"]

    # ---- 홈 일정 패널: 마일스톤 · 우선 라벨 ----

    def list_milestones(self) -> list[dict]:
        """열린 마일스톤. 진행 숫자는 마일스톤의 open/closed_issues 가 아니라 milestone_issues 로 센다."""
        data = self._call("GET", f"{self.API}/repos/{self.target}/milestones?state=open&per_page=50")
        return [_milestone(m) for m in data]

    def milestone_issues(self, number: int) -> list[dict]:
        """마일스톤에 묶인 이슈(열린 것 · 닫힌 것, PR 뺌)."""
        data = self._call("GET", f"{self.API}/repos/{self.target}/issues?milestone={number}&state=all&per_page=100")
        return [_schedule_issue(i) for i in data if "pull_request" not in i]

    def open_issues_without_milestone(self) -> list[dict]:
        """마일스톤이 없는 열린 이슈(PR 뺌)."""
        data = self._call("GET", f"{self.API}/repos/{self.target}/issues?milestone=none&state=open&per_page=100")
        return [_schedule_issue(i) for i in data if "pull_request" not in i]

    def create_milestone(self, title: str, due_on: str | None, description: str) -> dict:
        body = {"title": title, "due_on": _due_on(due_on), "description": description}
        return _milestone(self._call("POST", f"{self.API}/repos/{self.target}/milestones", body))

    def update_milestone(self, number: int, title: str, due_on: str | None, description: str) -> dict:
        body = {"title": title, "due_on": _due_on(due_on), "description": description}
        return _milestone(self._call("PATCH", f"{self.API}/repos/{self.target}/milestones/{number}", body))

    def set_milestone(self, issue: int, milestone: int) -> None:
        self._call("PATCH", f"{self.API}/repos/{self.target}/issues/{issue}", {"milestone": milestone})

    def set_priority(self, issue: int, labels: list[str], rank: int | None) -> None:
        """지금 라벨에서 `우선 N`을 모두 빼고 rank 가 있으면 `우선 {rank}`를 더해 한 번에 바꾼다."""
        kept = [label for label in labels if priority_of([label]) is None]
        if rank is not None:
            kept.append(f"우선 {rank}")
        self._call("PUT", f"{self.API}/repos/{self.target}/issues/{issue}/labels", {"labels": kept})


def _due_on(day: str | None) -> str | None:
    """`YYYY-MM-DD` → GitHub 에 보낼 시각. 정오(UTC)로 보내 어느 시간대에서도 날짜가 바뀌지 않게 한다."""
    return f"{day}T12:00:00Z" if day else None


def _milestone(m: dict) -> dict:
    return {"number": m["number"], "title": m["title"], "description": m.get("description") or "",
            "due_on": m.get("due_on"), "url": m["html_url"]}


def _schedule_issue(i: dict) -> dict:
    assignee = i.get("assignee")
    return {"number": i["number"], "title": i["title"], "body": i.get("body") or "", "state": i["state"],
            "labels": [x["name"] if isinstance(x, dict) else x for x in i.get("labels", [])],
            "assignee": assignee["login"] if assignee else None, "url": i["html_url"]}


class NotionTracker(_Base):
    name = "Notion"
    API = "https://api.notion.com/v1"

    def __init__(self, database_id: str, token: str, http: Http = urllib_http):
        super().__init__(notion_id(database_id), http)
        self.token = token
        self._title_key: str | None = None

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.token}", "Notion-Version": NOTION_VERSION}

    def where(self) -> str:
        return f"Notion 데이터베이스 {self.target[:8]}…"

    def _title_property(self) -> str:
        """데이터베이스마다 제목 칸 이름이 다르다(«이름» · «Name» …). 구조에서 찾는다."""
        if self._title_key is None:
            props = self._call("GET", f"{self.API}/databases/{self.target}")["properties"]
            self._title_key = next((k for k, v in props.items() if v.get("type") == "title"), None)
            if self._title_key is None:
                raise TrackerError("Notion: 데이터베이스에 제목 칸이 없다")
        return self._title_key

    def list_items(self, limit: int = 10) -> list[Item]:
        key = self._title_property()
        data = self._call("POST", f"{self.API}/databases/{self.target}/query",
                          {"page_size": limit, "sorts": [{"timestamp": "created_time", "direction": "descending"}]})
        return [Item(p["id"], _notion_title(p["properties"].get(key)), p["url"]) for p in data["results"]]

    def create_item(self, title: str, body: str, labels: tuple[str, ...] = ()) -> Item:   # 라벨은 GitHub 만 쓴다
        key = self._title_property()
        page = self._call("POST", f"{self.API}/pages", {
            "parent": {"database_id": self.target},
            "properties": {key: {"title": [{"text": {"content": title[:NOTION_TEXT_LIMIT]}}]}},
            "children": [{"object": "block", "type": "paragraph", "paragraph": {"rich_text": [{"text": {"content": part}}]}}
                         for part in _chunks(body)],
        })
        return Item(page["id"], title, page["url"])

    def comment(self, ref: str, body: str) -> str:
        self._call("POST", f"{self.API}/comments", {
            "parent": {"page_id": ref.strip()},
            "rich_text": [{"text": {"content": part}} for part in _chunks(body)],
        })
        return f"https://www.notion.so/{ref.strip().replace('-', '')}"


def notion_id(text: str) -> str:
    """노션 주소 · 하이픈 섞인 ID · 32자리 ID 에서 데이터베이스 ID 32자리를 뽑는다. ?v= 뒤의 보기 ID 는 버린다.
    32자리가 없으면 하이픈만 떼고 그대로 쓴다(틀렸으면 연결 확인에서 Notion 이 알려 준다)."""
    path = (text or "").strip().split("?")[0].split("#")[0]
    runs = re.findall(r"[0-9a-fA-F]{32,}", path.replace("-", "") if _UUID.search(path) else path)
    return runs[-1][-32:].lower() if runs else path.replace("-", "")


_UUID = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")


def notion_databases(token: str, http: Http = urllib_http, limit: int = 50) -> list[dict]:
    """토큰(통합)이 볼 수 있는 데이터베이스 목록. 노션에서 «연결»로 통합을 추가한 데이터베이스만 보인다."""
    finder = NotionTracker("", token, http)
    data = finder._call("POST", f"{NotionTracker.API}/search",
                        {"filter": {"property": "object", "value": "database"}, "page_size": limit})
    return [{"id": d["id"].replace("-", ""), "title": _notion_title({"title": d.get("title")}) or "(제목 없음)",
             "url": d.get("url", "")} for d in data["results"]]


class JiraTracker(_Base):
    name = "Jira"

    def __init__(self, project_key: str, base_url: str, email: str, token: str, http: Http = urllib_http):
        super().__init__(project_key.strip().upper(), http)
        self.base = base_url.rstrip("/")
        self.auth = base64.b64encode(f"{email}:{token}".encode()).decode()

    def _headers(self) -> dict:
        return {"Authorization": f"Basic {self.auth}", "Accept": "application/json"}

    def where(self) -> str:
        return f"Jira 프로젝트 {self.target}"

    def list_items(self, limit: int = 10) -> list[Item]:
        jql = urllib.parse.quote(f"project = {self.target} ORDER BY created DESC")
        data = self._call("GET", f"{self.base}/rest/api/3/search/jql?jql={jql}&maxResults={limit}&fields=summary,status")
        return [Item(i["key"], i["fields"]["summary"], f"{self.base}/browse/{i['key']}",
                     (i["fields"].get("status") or {}).get("name", "")) for i in data["issues"]]

    def create_item(self, title: str, body: str, labels: tuple[str, ...] = ()) -> Item:   # 라벨은 GitHub 만 쓴다
        made = self._call("POST", f"{self.base}/rest/api/3/issue", {"fields": {
            "project": {"key": self.target}, "summary": title, "issuetype": {"name": "Task"}, "description": _adf(body)}})
        return Item(made["key"], title, f"{self.base}/browse/{made['key']}")

    def comment(self, ref: str, body: str) -> str:
        key = ref.strip().upper()
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*-\d+", key):
            raise TrackerError(f"Jira 이슈 키가 아니다: {ref}")
        self._call("POST", f"{self.base}/rest/api/3/issue/{key}/comment", {"body": _adf(body)})
        return f"{self.base}/browse/{key}"


class ConfluenceTracker(_Base):
    """Confluence Cloud 스페이스. Jira 와 같은 아틀라시안 사이트 주소 · 이메일 · API 토큰(Basic 인증)을 쓴다."""

    name = "Confluence"

    def __init__(self, space_key: str, base_url: str, email: str, token: str, http: Http = urllib_http):
        super().__init__(space_key.strip().upper(), http)
        self.site = base_url.rstrip("/")
        self.api = f"{self.site}/wiki/rest/api"
        self.auth = base64.b64encode(f"{email}:{token}".encode()).decode()

    def _headers(self) -> dict:
        return {"Authorization": f"Basic {self.auth}", "Accept": "application/json"}

    def where(self) -> str:
        return f"Confluence 스페이스 {self.target}"

    def _item(self, page: dict) -> Item:
        return Item(str(page["id"]), page.get("title", ""), f"{self.site}/wiki{(page.get('_links') or {}).get('webui', '')}")

    def list_items(self, limit: int = 10) -> list[Item]:
        cql = urllib.parse.quote(f'space = "{self.target}" and type = page order by created desc')
        data = self._call("GET", f"{self.api}/content/search?cql={cql}&limit={limit}")
        return [self._item(p) for p in data.get("results", [])]

    def create_item(self, title: str, body: str, labels: tuple[str, ...] = ()) -> Item:   # 라벨은 GitHub 만 쓴다
        page = self._call("POST", f"{self.api}/content", {
            "type": "page", "title": title, "space": {"key": self.target},
            "body": {"storage": {"value": _storage(body), "representation": "storage"}}})
        return self._item(page)

    def comment(self, ref: str, body: str) -> str:
        page_id = ref.strip()
        if not page_id.isdigit():
            raise TrackerError(f"Confluence 페이지 ID가 아니다: {ref}")
        self._call("POST", f"{self.api}/content", {
            "type": "comment", "container": {"id": page_id, "type": "page"},
            "body": {"storage": {"value": _storage(body), "representation": "storage"}}})
        return f"{self.site}/wiki/pages/viewpage.action?pageId={page_id}"


def _storage(text: str) -> str:
    """글을 Confluence 저장 형식(XHTML)으로. 줄마다 문단, 특수 문자는 이스케이프."""
    return "".join(f"<p>{html.escape(line)}</p>" for line in (text or "").splitlines() or [""])


class SlackTracker(_Base):
    """Slack 채널. 봇 토큰(chat:write, channels:history)으로 메시지를 쓰고 읽는다.
    Slack API는 실패해도 HTTP 200에 {"ok": false, "error": ...}를 준다."""

    name = "Slack"
    API = "https://slack.com/api"

    def __init__(self, channel: str, token: str, http: Http = urllib_http):
        super().__init__(channel.strip().lstrip("#"), http)
        self.token = token

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.token}"}

    def _slack(self, method: str, http_method: str = "POST", body=None, query: str = "") -> dict:
        data = self._call(http_method, f"{self.API}/{method}{query}", body)
        if not data or not data.get("ok"):
            error = (data or {}).get("error", "알 수 없는 오류")
            reason = {"not_in_channel": "봇이 채널에 없다(채널에서 /invite로 봇을 초대한다)",
                      "channel_not_found": f"채널을 찾지 못했다: {self.target}",
                      "invalid_auth": "토큰이 틀렸거나 만료됐다", "missing_scope": "토큰 권한이 모자란다"}.get(error, error)
            raise TrackerError(f"Slack: {reason}")
        return data

    def where(self) -> str:
        return f"Slack 채널 {self.target}"

    def _link(self, ts: str) -> str:
        try:
            return self._slack("chat.getPermalink", "GET", query=f"?channel={self.target}&message_ts={ts}")["permalink"]
        except TrackerError:
            return ""

    def list_items(self, limit: int = 10) -> list[Item]:
        data = self._slack("conversations.history", "GET", query=f"?channel={self.target}&limit={limit}")
        return [Item(m["ts"], (m.get("text") or "").splitlines()[0][:80] if m.get("text") else "(첨부)", "")
                for m in data.get("messages", [])]

    def create_item(self, title: str, body: str, labels: tuple[str, ...] = ()) -> Item:   # 라벨은 GitHub 만 쓴다
        data = self._slack("chat.postMessage", body={"channel": self.target, "text": f"*{title}*\n{body}"})
        return Item(data["ts"], title, self._link(data["ts"]))

    def comment(self, ref: str, body: str) -> str:
        data = self._slack("chat.postMessage", body={"channel": self.target, "thread_ts": ref.strip(), "text": body})
        return self._link(data["ts"])


def make_tracker(kind: str, target: str, env: Mapping[str, str] = os.environ, http: Http = urllib_http,
                 embedder=None):
    """프로젝트의 연결로 어댑터를 만든다. 쓸 수 없으면 이유를 담아 TrackerError. embedder 는 GitHub 의 비슷한 항목 찾기에 쓴다."""
    target = (target or "").strip()
    if kind == "none" or kind not in KINDS:
        raise TrackerError("이 프로젝트는 작업 보관소에 연결되지 않았다")
    if not target:
        raise TrackerError(f"{KINDS[kind]} 연결 대상이 비어 있다: 프로젝트 설정에서 {TARGET_HINTS[kind]}를 넣는다")
    missing = [k for k in ENV_KEYS[kind] if not env.get(k)]
    if missing:
        raise TrackerError(f"{KINDS[kind]} 토큰이 없다: host/.env에 {', '.join(missing)}를 넣는다")
    if kind == "github":
        return GitHubTracker(target, env["GITHUB_TOKEN"], http, embedder)
    if kind == "notion":
        return NotionTracker(target, env["NOTION_TOKEN"], http)
    if kind == "slack":
        return SlackTracker(target, env["SLACK_BOT_TOKEN"], http)
    if kind == "confluence":
        return ConfluenceTracker(target, env["JIRA_BASE_URL"], env["JIRA_EMAIL"], env["JIRA_API_TOKEN"], http)
    return JiraTracker(target, env["JIRA_BASE_URL"], env["JIRA_EMAIL"], env["JIRA_API_TOKEN"], http)


ENV_KEYS = {
    "github": ["GITHUB_TOKEN"],
    "notion": ["NOTION_TOKEN"],
    "jira": ["JIRA_BASE_URL", "JIRA_EMAIL", "JIRA_API_TOKEN"],
    "confluence": ["JIRA_BASE_URL", "JIRA_EMAIL", "JIRA_API_TOKEN"],   # Jira 와 같은 아틀라시안 계정
    "slack": ["SLACK_BOT_TOKEN"],
}

# 앱 설정의 토큰 입력칸. secret 은 저장 뒤 다시 보여 주지 않는다(주소 · 이메일은 보여 준다)
_ATLASSIAN = [
    {"key": "JIRA_BASE_URL", "label": "아틀라시안 사이트 주소(예: https://팀.atlassian.net)", "secret": False},
    {"key": "JIRA_EMAIL", "label": "아틀라시안 계정 이메일", "secret": False},
    {"key": "JIRA_API_TOKEN", "label": "아틀라시안 API 토큰", "secret": True},
]
CREDENTIAL_FIELDS = {
    "github": [{"key": "GITHUB_TOKEN", "label": "GitHub 토큰(Issues · Pull requests 읽기 · 쓰기)", "secret": True}],
    "notion": [{"key": "NOTION_TOKEN", "label": "Notion 통합 토큰(데이터베이스에 통합을 연결)", "secret": True}],
    "jira": _ATLASSIAN,
    "confluence": _ATLASSIAN,
    "slack": [{"key": "SLACK_BOT_TOKEN", "label": "Slack 봇 토큰(chat:write · channels:history)", "secret": True}],
}


def configured(env: Mapping[str, str] = os.environ) -> dict[str, bool]:
    """종류별로 .env에 필요한 값이 다 있는지(값은 내보내지 않는다)."""
    return {kind: all(env.get(k) for k in keys) for kind, keys in ENV_KEYS.items()}


def _chunks(text: str) -> list[str]:
    parts = []
    for line in (text or "").splitlines() or [""]:
        parts += [line[i:i + NOTION_TEXT_LIMIT] for i in range(0, max(len(line), 1), NOTION_TEXT_LIMIT)]
    return parts


def _github_text(item: dict) -> str:
    return f"{item['title']}\n{item.get('body') or ''}"


def _word_hits(text: str, items: list[dict]) -> list[dict]:
    """두 글자 이상 낱말이 많이 겹치는 순서로, 두 낱말 이상 겹친 것만(낱말이 하나뿐이면 하나만 겹쳐도)."""
    words = [w for w in text.split() if len(w) >= 2]
    if not words:
        return []
    need = min(2, len(words))
    scored = [(sum(w in _github_text(i) for w in words), i) for i in items]
    return [i for n, i in sorted((pair for pair in scored if pair[0] >= need), key=lambda pair: -pair[0])]


def _closest(embedder, text: str, items: list[dict]) -> list[dict]:
    """지금 말과 이슈 제목의 유사도가 기준값 이상인 이슈, 높은 순서. 본문은 넣지 않는다(본문까지 넣으면 점수가 서로 붙었다, 10/29)."""
    vectors = embedder.embed([text] + [i["title"] for i in items])
    scored = [(cosine(vectors[0], v), i) for v, i in zip(vectors[1:], items)]
    return [i for score, i in sorted(scored, key=lambda pair: -pair[0]) if score >= embedder.min_score]


NOTE_CHARS = 160


def _note(body: str | None) -> str:
    text = " ".join((body or "").split())
    return text if len(text) <= NOTE_CHARS else text[:NOTE_CHARS] + "…"


def _github_item(item: dict) -> Item:
    # 라벨(예: 보류)도 상태 옆에 붙인다 — 분류가 «이미 정한 · 보류한 일»을 알아보게(C5 10/26)
    labels = ", ".join(label["name"] for label in item.get("labels") or [] if label.get("name"))
    state = _github_state(item) + (f" · {labels}" if labels else "")
    return Item(f"#{item['number']}", item["title"], item["html_url"], state, _note(item.get("body")))


def _github_state(item: dict) -> str:
    if "pull_request" not in item:
        return "열림" if item["state"] == "open" else "닫힘"
    if item["state"] == "open":
        return "PR 열림"
    return "PR 병합" if (item["pull_request"] or {}).get("merged_at") else "PR 닫힘"


def _notion_title(prop) -> str:
    return "".join(t.get("plain_text", "") for t in (prop or {}).get("title", []))


def _adf(text: str) -> dict:
    """Jira 설명 · 댓글 형식(Atlassian Document Format): 줄마다 문단 하나."""
    return {"type": "doc", "version": 1, "content": [
        {"type": "paragraph", "content": [{"type": "text", "text": line}] if line else []}
        for line in (text or "").splitlines() or [""]]}
