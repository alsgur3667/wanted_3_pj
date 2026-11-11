"""끝난 뒤 · 기록 탭 · 로그 API(11/06 설계 «main 병합» · «다시 시도» · «실행 기록» · «API»).

GitHub 호출은 가짜로 대신한다. 실제 병합 · 실제 재시도는 하지 않는다.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent_host import automation_view as view
from agent_host.api import create_app
from agent_host.jobs.direction import Direction
from agent_host.llm import FakeLLM

HOST = Path(__file__).resolve().parent.parent
H = {"X-Agent-Host": "1"}
PR = "https://github.com/me/repo/pull/5"


def _lines(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def _run(folder: Path, run_id: str, **fields) -> Path:
    run = folder / "runs" / run_id
    run.mkdir(parents=True, exist_ok=True)
    data = {"id": run_id, "repo": "me/repo", "status": "done", "started_at": "2026-11-06T10:00:00", "ended_at": "2026-11-06T10:30:00", **fields}
    (run / "run.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return run


def _job(folder: Path, job: str, status: str, *, calls=(), problems=(), attempts: int = 1) -> None:
    _lines(folder / job / "progress.jsonl", [
        {"at": "2026-11-06T10:01:00", "step": "design", "attempt": 0, "ok": True, "note": ""},
        {"at": "2026-11-06T10:20:00", "step": "submit", "attempt": attempts, "ok": None, "note": status},
    ])
    _lines(folder / job / "calls.jsonl", list(calls))
    _lines(folder / job / "problems.jsonl", list(problems))


@pytest.fixture
def home(tmp_path, monkeypatch):
    """r1 은 지난 실행(끝났고 사람이 결정하지 않은 #5), r2 는 최근 실행(#7 합침 · #8 포기 · #9 건너뜀)."""
    folder = tmp_path / "jobs"
    monkeypatch.setenv("AGENT_JOBS_DIR", str(folder))
    _run(folder, "r1", jobs={"5": "job-5"}, titles={"5": "지난 일"}, started_at="2026-11-05T09:00:00")
    _job(folder, "job-5", "done")
    r2 = _run(folder, "r2", started_at="2026-11-06T10:00:00", jobs={"7": "job-7", "8": "job-8"}, titles={"7": "성운", "8": "별"},
              plan=[{"number": 7, "title": "성운", "after": []}, {"number": 8, "title": "별", "after": []}, {"number": 9, "title": "은하", "after": [8]}],
              integration={"branch": "auto/r2", "merged": [7], "rows": [{"number": 7, "job": "job-7", "sha": "abc"}], "merging": None, "pr": PR,
                           "final_failed": [], "review": "", "main_conflict": False, "error": ""})
    _lines(r2 / "events.jsonl", [{"at": "2026-11-06T10:25:00", "kind": "job_skipped", "issue": 9, "note": "앞 이슈 #8 이 합쳐지지 않았다"}])
    (r2 / "report.md").write_text("# 보고서\n\n## 결론\n\n합침 1\n", encoding="utf-8")
    (r2 / "metrics.json").write_text(json.dumps({"sec": 1800, "first_try": 1, "issues": [
        {"number": 7, "job": "job-7", "status": "done", "attempts": 1, "sec": 600, "tokens": {"input": 10, "output": 90}},
        {"number": 8, "job": "job-8", "status": "gave_up", "attempts": 3, "sec": 900, "tokens": {"input": 20, "output": 180}}]}), encoding="utf-8")
    _job(folder, "job-7", "done", calls=[
        {"call": 1, "step": "implement", "requested": "sonnet", "sec": 120, "ok": True},
        {"call": 2, "step": "review", "requested": "haiku", "sec": 30, "ok": True},
        {"call": 3, "step": "acceptance", "requested": "opus", "sec": 60, "ok": True},
    ], problems=[
        {"at": "2026-11-06T10:05:00", "kind": "review_fix", "step": "review", "attempt": 1, "summary": "고쳐라", "call": 2, "handled": ""},
        {"at": "2026-11-06T10:06:00", "kind": "denied", "step": "implement", "attempt": 1, "summary": "막힌 명령", "call": 1, "handled": ""},
    ])
    _job(folder, "job-8", "gave_up", attempts=3, calls=[{"call": 1, "step": "acceptance", "requested": "haiku", "sec": 30, "ok": True}],
         problems=[{"at": "2026-11-06T10:15:00", "kind": "qa_test", "step": "arbitrate", "attempt": 1, "summary": "시험이 틀렸다", "call": None, "handled": ""}])
    return folder


class FakeGh:
    def __init__(self, head="abc", state="OPEN", draft=True, me="me"):
        self.head, self.state, self.draft, self.login = head, state, draft, me
        self.calls: list[tuple] = []

    def me(self) -> str:
        return self.login

    def pr_view(self, url: str) -> dict:
        self.calls.append(("view", url))
        return {"url": url, "state": self.state, "isDraft": self.draft, "headRefOid": self.head, "baseRefName": "main"}

    def pr_ready(self, url: str) -> None:
        self.calls.append(("ready", url))
        self.draft = False

    def pr_merge(self, url: str, method: str, sha: str) -> None:
        self.calls.append(("merge", url, method, sha))
        self.state = "MERGED"


class Launch:
    def __init__(self):
        self.calls = []

    def __call__(self, d):
        self.calls.append(d.id)
        return 99

    def alive(self, d):
        return "dead"


def _client(tmp_path, gh=None, launch=None):
    launch = launch or Launch()
    app = create_app(HOST, FakeLLM([]), tmp_path / "t.db", automation_launch=launch, automation_alive=launch.alive,
                     automation_me=lambda: "me", automation_gh=gh or FakeGh())
    return TestClient(app, base_url="http://127.0.0.1")


# ---------- 버그 (a) · (b): 진행 화면과 홈의 숫자 ----------

def test_실행_상세에는_그_실행의_이슈만_있다(tmp_path, home):
    run = _client(tmp_path).get("/automation/runs/r2", headers=H).json()
    assert [i["number"] for i in run["issues"]] == [7, 8, 9]


def test_합친_이슈는_끝남_열로_간다(tmp_path, home):
    run = _client(tmp_path).get("/automation/runs/r2", headers=H).json()
    states = {i["number"]: i["state"] for i in run["issues"]}
    assert states == {7: "done", 8: "waiting", 9: "skipped"}
    assert next(i for i in run["issues"] if i["number"] == 7)["merged"] is True


def test_요약의_확인할_이슈는_최근_실행의_포기_막힘_건너뜀만_센다(tmp_path, home):
    got = _client(tmp_path).get("/automation/summary", headers=H).json()
    assert got["latest"] == "r2" and got["waiting"] == 2
    assert got["counts"] == {"merged": 1, "gave_up": 1, "blocked": 0, "skipped": 1}
    assert got["review"] is True      # main 으로 보낼 PR 이 남아 있다


# ---------- 끝난 뒤 ----------

def test_끝난_뒤_화면의_값(tmp_path, home):
    got = _client(tmp_path).get("/automation/runs/r2/review", headers=H).json()
    assert got["branch"] == "auto/r2" and got["pr"] == PR and got["owner"] == "me"
    assert got["method"] == "merge" and got["merge"] is None
    assert [(i["number"], i["state"]) for i in got["issues"]] == [(7, "done"), (8, "waiting"), (9, "skipped")]
    assert got["counts"]["merged"] == 1 and got["report"].startswith("# 보고서")


def test_PR_상태를_다시_읽는다(tmp_path, home):
    got = _client(tmp_path, gh=FakeGh(me="other")).get("/automation/runs/r2/pr", headers=H).json()
    assert got == {"url": PR, "state": "OPEN", "draft": True, "head": "abc", "me": "other", "owner": "me", "is_owner": False}


def test_승인한_커밋이면_초안을_풀고_고른_방식으로_병합한다(tmp_path, home):
    gh = FakeGh()
    c = _client(tmp_path, gh=gh)
    got = c.post("/automation/runs/r2/merge", headers=H, json={"method": "squash", "commit": "abc"})
    assert got.status_code == 200, got.text
    assert ("ready", PR) in gh.calls and ("merge", PR, "squash", "abc") in gh.calls
    review = c.get("/automation/runs/r2/review", headers=H).json()
    assert review["merge"]["method"] == "squash" and review["merge"]["commit"] == "abc"
    assert review["method"] == "squash"     # 저장소마다 마지막 방식을 기억한다
    assert c.get("/automation/summary", headers=H).json()["review"] is True     # 포기 · 건너뜀은 아직 볼 것이다


def test_PR_머리가_바뀌었으면_거절한다(tmp_path, home):
    gh = FakeGh(head="new")
    got = _client(tmp_path, gh=gh).post("/automation/runs/r2/merge", headers=H, json={"method": "merge", "commit": "abc"})
    assert got.status_code == 409 and "커밋" in got.json()["detail"]
    assert not [c for c in gh.calls if c[0] in ("merge", "ready")]


def test_열려_있지_않은_PR_은_병합하지_않는다(tmp_path, home):
    gh = FakeGh(state="CLOSED")
    assert _client(tmp_path, gh=gh).post("/automation/runs/r2/merge", headers=H, json={"method": "merge", "commit": "abc"}).status_code == 409
    assert not [c for c in gh.calls if c[0] == "merge"]


def test_주인이_아니면_소유자_확인을_받아야_병합한다(tmp_path, home):
    gh = FakeGh(me="other")
    c = _client(tmp_path, gh=gh)
    no = c.post("/automation/runs/r2/merge", headers=H, json={"method": "merge", "commit": "abc"})
    assert no.status_code == 409 and "소유자" in no.json()["detail"]
    assert c.post("/automation/runs/r2/merge", headers=H, json={"method": "merge", "commit": "abc", "owner_ok": True}).status_code == 200


def test_없는_방식은_거절한다(tmp_path, home):
    assert _client(tmp_path).post("/automation/runs/r2/merge", headers=H, json={"method": "rebase", "commit": "abc"}).status_code == 422


def test_PR_이_없는_실행은_병합할_것이_없다(tmp_path, home):
    assert _client(tmp_path).post("/automation/runs/r1/merge", headers=H, json={"method": "merge", "commit": "abc"}).status_code == 409


# ---------- 다시 시도 ----------

def test_다시_시도는_요청을_명령_파일로_남긴다(tmp_path, home):
    got = _client(tmp_path).post("/automation/jobs/job-8/retry", headers=H, json={"note": "시험을 먼저 고쳐 줘", "attempts": 3})
    assert got.status_code == 200 and got.json()["how"] == "recorded"
    rows = [json.loads(x) for x in (home / "job-8" / "retry_requests.jsonl").read_text(encoding="utf-8").splitlines()]
    assert rows[0]["note"] == "시험을 먼저 고쳐 줘" and rows[0]["attempts"] == 3 and rows[0]["number"] == 8


@pytest.mark.parametrize("body", [{"note": "", "attempts": 3}, {"note": "x", "attempts": 2}])
def test_다시_시도_값이_틀리면_거절한다(tmp_path, home, body):
    assert _client(tmp_path).post("/automation/jobs/job-8/retry", headers=H, json=body).status_code == 422


def test_없는_작업은_다시_시도할_수_없다(tmp_path, home):
    assert _client(tmp_path).post("/automation/jobs/없음/retry", headers=H, json={"note": "x", "attempts": 1}).status_code == 404


def test_방향이_선택을_기다리면_같은_방향으로_다시를_고른다(tmp_path, home):
    d = Direction.create(home, tmp_path, "me/repo", "별을 그린다", {"mode": "direct"}, [], "me")
    d.data.update(status="waiting", wait={"kind": "failed", "chunk": 1, "reason": "포기"}, chunks=[{"n": 1, "run_id": "r2", "result": {"merged": [7]}}])
    d.save()
    run = json.loads((home / "runs" / "r2" / "run.json").read_text(encoding="utf-8"))
    run["direction"] = {"id": d.id, "chunk": 1}
    (home / "runs" / "r2" / "run.json").write_text(json.dumps(run), encoding="utf-8")
    launch = Launch()
    got = _client(tmp_path, launch=launch).post("/automation/jobs/job-8/retry", headers=H, json={"note": "더 작게 나눠", "attempts": 1})
    assert got.status_code == 200 and got.json()["how"] == "direction"
    after = Direction.load(home, d.id)
    assert after.data["wait"] is None and after.data["choice_kind"] == "retry"
    assert "#8" in after.data["added"][-1]["text"] and "더 작게 나눠" in after.data["added"][-1]["text"]
    assert launch.calls == [d.id]


# ---------- 오판 표시 ----------

def test_오판은_추가_기록으로_남기고_원래_기록을_고치지_않는다(tmp_path, home):
    c = _client(tmp_path)
    before = (home / "job-7" / "problems.jsonl").read_bytes()
    assert c.post("/automation/jobs/job-7/problems/0/misjudged", headers=H, json={"note": "지적이 틀렸다"}).status_code == 200
    assert c.post("/automation/jobs/job-7/problems/0/misjudged", headers=H, json={"note": "두 번"}).status_code == 200
    assert (home / "job-7" / "problems.jsonl").read_bytes() == before
    assert len((home / "job-7" / "misjudged.jsonl").read_text(encoding="utf-8").splitlines()) == 1
    rows = c.get("/automation/jobs/job-7/problems", headers=H).json()
    assert rows[0]["misjudged"] is True and rows[0]["misjudged_note"] == "지적이 틀렸다" and rows[1].get("misjudged") is not True


def test_리뷰_지적_판정_줄이_아니면_오판으로_표시하지_않는다(tmp_path, home):
    c = _client(tmp_path)
    assert c.post("/automation/jobs/job-7/problems/1/misjudged", headers=H, json={}).status_code == 409
    assert c.post("/automation/jobs/job-7/problems/9/misjudged", headers=H, json={}).status_code == 404


# ---------- 기록 탭 ----------

def test_기록_탭의_요약과_순위(tmp_path, home):
    got = _client(tmp_path).get("/automation/history", headers=H).json()
    assert got["repos"] == ["me/repo"]
    t = got["totals"]
    assert (t["merged"], t["tried"], t["first_try"], t["false_done"]) == (2, 3, 1, 0)     # 지난 실행의 #5 도 끝났다
    assert t["avg_issue_sec"] == 750 and t["avg_issue_tokens"] == 150
    assert got["problems"][0] == {"kind": "review_fix", "count": 1} and {p["kind"] for p in got["problems"]} == {"review_fix", "denied", "qa_test"}
    roles = {(r["step"], r["model"]): r for r in got["roles"]}
    assert roles[("implement", "sonnet")]["calls"] == 1 and roles[("implement", "sonnet")]["avg_sec"] == 120
    assert roles[("review", "haiku")]["flags"] == 1 and roles[("review", "haiku")]["misjudged"] == 0
    assert roles[("acceptance", "haiku")]["misjudged"] == 1    # 판정이 시험 쪽이 틀렸다고 본 횟수
    assert roles[("implement", "sonnet")]["flags"] is None


def test_기록_탭의_지난_실행(tmp_path, home):
    rows = _client(tmp_path).get("/automation/history", headers=H).json()["rows"]
    assert [r["id"] for r in rows] == ["r2", "r1"]
    r2 = rows[0]
    assert (r2["kind"], r2["merged"], r2["gave_up"], r2["skipped"], r2["sec"], r2["tokens"]) == ("run", 1, 1, 1, 1800, 300)
    assert r2["result"] == "PR 병합 대기" and r2["open"] == "r2"


def test_오판을_표시하면_역할표에_센다(tmp_path, home):
    c = _client(tmp_path)
    c.post("/automation/jobs/job-7/problems/0/misjudged", headers=H, json={})
    roles = {(r["step"], r["model"]): r for r in c.get("/automation/history", headers=H).json()["roles"]}
    assert roles[("review", "haiku")]["misjudged"] == 1


def test_방향은_한_줄로_묶는다(tmp_path, home):
    d = Direction.create(home, tmp_path, "me/repo", "별을 그린다\n둘째 줄", {"mode": "direct"}, [], "me")
    d.data.update(status="done", end_pr=PR, chunks=[{"n": 1, "run_id": "r2", "result": {"merged": [7], "gave_up": [8], "blocked": [], "skipped": [{"number": 9}]}}],
                  issues=[{"key": "a", "chunk": 1, "number": 7, "state": "merged"}, {"key": "b", "chunk": 1, "number": 8, "state": "gave_up"}])
    d.save()
    run = json.loads((home / "runs" / "r2" / "run.json").read_text(encoding="utf-8"))
    run["direction"] = {"id": d.id, "chunk": 1}
    (home / "runs" / "r2" / "run.json").write_text(json.dumps(run), encoding="utf-8")
    rows = _client(tmp_path).get("/automation/history", headers=H).json()["rows"]
    assert [r["kind"] for r in rows] == ["direction", "run"]
    row = rows[0]
    assert (row["id"], row["text"], row["chunks"], row["issues"], row["merged"], row["pr"], row["open"]) == (d.id, "별을 그린다", 1, 2, 1, PR, "r2")


def _two_chunk_direction(tmp_path, home):
    d = Direction.create(home, tmp_path, "me/repo", "사무실을 옮긴다", {"mode": "direct"}, [], "me")
    d.data.update(status="done", pr_unit_now="chunk", chunks=[
        {"n": 1, "title": "뼈대", "run_id": "r1", "pr_url": "https://github.com/me/repo/pull/4", "branch": "auto/r1",
         "result": {"merged": [5], "gave_up": [], "blocked": [], "skipped": []}},
        {"n": 2, "title": "가구", "run_id": "r2", "pr_url": PR, "branch": "auto/r2",
         "result": {"merged": [7], "gave_up": [8], "blocked": [], "skipped": [{"number": 9}]}},
        {"n": 3, "title": "마무리", "result": None}])
    d.save()
    for rid, n in (("r1", 1), ("r2", 2)):
        path = home / "runs" / rid / "run.json"
        run = json.loads(path.read_text(encoding="utf-8"))
        run["direction"] = {"id": d.id, "chunk": n}
        path.write_text(json.dumps(run), encoding="utf-8")
    (home / "runs" / "r1" / "merge.json").write_text(json.dumps({"method": "merge", "at": "2026-11-06T11:00:00"}), encoding="utf-8")
    return d


def test_방향의_끝난_뒤_화면은_덩어리마다_결과를_보인다(tmp_path, home):
    """11/09 실시험 3: 덩어리 6개 · 18개를 합친 방향을 기록에서 열었더니 마지막 덩어리의 2개(#35 · #36)만 보였다."""
    _two_chunk_direction(tmp_path, home)
    got = _client(tmp_path).get("/automation/runs/r2/review", headers=H).json()
    chunks = got["chunks"]
    assert [(c["n"], c["title"], c["run"], c["current"]) for c in chunks] == [(1, "뼈대", "r1", False), (2, "가구", "r2", True), (3, "마무리", None, False)]
    assert (chunks[0]["merged"], chunks[0]["pr"], chunks[0]["merged_to_main"]) == ([5], "https://github.com/me/repo/pull/4", True)
    assert (chunks[1]["merged"], chunks[1]["gave_up"], chunks[1]["skipped"], chunks[1]["merged_to_main"]) == ([7], [8], [9], False)
    assert chunks[2]["state"] == "left" and chunks[1]["state"] == "ran"
    assert got["direction"]["merged"] == 2


def test_방향이_아닌_실행의_끝난_뒤_화면에는_덩어리가_없다(tmp_path, home):
    assert _client(tmp_path).get("/automation/runs/r2/review", headers=H).json()["chunks"] == []


def test_저장소와_기간으로_거른다(home):
    now = datetime(2026, 11, 6, 12, 0, 0)
    assert [r["id"] for r in view.history(home, repo="me/repo", days=1, now=now)["rows"]] == ["r2"]
    assert view.history(home, repo="남/repo", now=now)["rows"] == []
    assert len(view.history(home, now=now)["rows"]) == 2


# ---------- 화면 대조 그림(11/08 실행기 «look» 단계) ----------

PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000" "1f15c4890000000d49444154789c6360000002000100" "05fe02fea7d6a4e00000000049454e44ae426082")


def test_화면_대조_그림_목록과_판정_글(tmp_path, home):
    shots = home / "job-8" / "shots" / "a2"
    shots.mkdir(parents=True)
    (shots / "office.png").write_bytes(PNG)
    (shots / "office_shot_test.dart").write_text("x", encoding="utf-8")
    (home / "job-8" / "look-a2.txt").write_text("FIX 바닥이 평면이다", encoding="utf-8")
    c = _client(tmp_path)
    got = c.get("/automation/jobs/job-8/shots/2", headers=H).json()
    assert got == {"attempt": 2, "files": ["office.png"], "verdict": "FIX 바닥이 평면이다"}
    img = c.get("/automation/jobs/job-8/shots/2/office.png", headers=H)
    assert img.status_code == 200 and img.content == PNG and img.headers["content-type"] == "image/png"


def test_그림이_없으면_빈_목록이다(tmp_path, home):
    assert _client(tmp_path).get("/automation/jobs/job-8/shots/1", headers=H).json() == {"attempt": 1, "files": [], "verdict": None}


@pytest.mark.parametrize("path", ["/automation/jobs/job-8/shots/2/..%2F..%2Fproblems.jsonl", "/automation/jobs/job-8/shots/2/a.txt",
                                  "/automation/jobs/job-8/shots/2/없음.png", "/automation/jobs/..%2Fjob-7/shots/2", "/automation/jobs/job-8/shots/x"])
def test_그림_경로는_작업_기록_폴더_밖으로_나가지_못한다(tmp_path, home, path):
    (home / "job-8" / "shots" / "a2").mkdir(parents=True)
    got = _client(tmp_path).get(path, headers=H)
    assert got.status_code in (400, 404, 422) and "시험이 틀렸다" not in got.text


def test_끝난_실행은_숫자_기록으로_세어_실행마다_전체를_다시_읽지_않는다(home, monkeypatch):
    """11/08 실제 기록 36개 실행에서 기록 탭이 3.6초 걸렸다. 실행 상세가 매번 다른 실행을 모두 읽기 때문이다."""
    from agent_host.jobs import reading
    seen = []
    real = reading.run_detail
    monkeypatch.setattr(reading, "run_detail", lambda h, run_id, **k: seen.append(run_id) or real(h, run_id, **k))
    got = view.history(home, now=datetime(2026, 11, 6, 12, 0, 0))
    assert seen == ["r1"]      # 숫자 기록(metrics.json)이 없는 실행만 상세를 읽는다
    r2 = next(r for r in got["rows"] if r["id"] == "r2")
    assert (r2["merged"], r2["gave_up"], r2["skipped"], r2["tried"]) == (1, 1, 1, 2)


def test_GitHub_에서_이미_병합한_PR_은_확인으로_남기지_않는다(tmp_path, home):
    c = _client(tmp_path, gh=FakeGh(state="MERGED"))
    assert c.get("/automation/summary", headers=H).json()["review"] is True
    assert c.get("/automation/runs/r2/pr", headers=H).json()["state"] == "MERGED"
    got = c.get("/automation/summary", headers=H).json()
    assert got["review"] is True and got["waiting"] == 2     # 포기 · 건너뜀은 아직 볼 것이다
    (home / "job-8" / "progress.jsonl").unlink()
    (home / "runs" / "r2" / "events.jsonl").unlink()
    run = json.loads((home / "runs" / "r2" / "run.json").read_text(encoding="utf-8"))
    run.update(jobs={"7": "job-7"}, plan=[{"number": 7, "title": "성운", "after": []}])
    (home / "runs" / "r2" / "run.json").write_text(json.dumps(run), encoding="utf-8")
    assert c.get("/automation/summary", headers=H).json()["review"] is False


# ---------- 사람 판단(11/09 설계 «사람 판단 화면») ----------

SPEC_BODY = "## 만들 것\n고양이\n\n## 확인 방법\n시험\n\n## 화면 기준\n그림: orig.png\n촬영: app/test_shots/cat_shot_test.dart\n- 앉아 있다\n- 꼬리를 세운다\n"


def _judge_world(tmp_path, home, status="done", spec=True):
    d = Direction.create(home, tmp_path, "me/repo", "사무실", {"mode": "direct"}, [], "me")
    d.data.update(status=status, chunks=[{"n": 1, "title": "가구", "run_id": "r2", "pr_url": PR, "branch": "auto/r2", "result": {"merged": [7], "gave_up": [8]}}],
                  issues=[{"key": "cat", "chunk": 1, "number": 8, "title": "별", "body": SPEC_BODY if spec else "## 만들 것\nx\n\n## 확인 방법\ny",
                           "after": [], "state": "gave_up"},
                          {"key": "walk", "chunk": 1, "number": 9, "title": "은하", "body": "x", "after": ["cat"], "state": "skipped"}])
    d.save()
    (d.dir / "refs").mkdir(exist_ok=True)
    (d.dir / "refs" / "orig.png").write_bytes(b"\x89PNG ref")
    path = home / "runs" / "r2" / "run.json"
    run = json.loads(path.read_text(encoding="utf-8"))
    run["direction"] = {"id": d.id, "chunk": 1}
    path.write_text(json.dumps(run), encoding="utf-8")
    job = home / "job-8"
    if spec:
        for folder in ("shots/a2", "shots/a3", "shots/before-abc1234"):
            (job / folder).mkdir(parents=True, exist_ok=True)
            (job / folder / "office.png").write_bytes(b"\x89PNG " + folder.encode())
        (job / "look-a3.txt").write_text("FIX\n고양이가 엎드려 있다", encoding="utf-8")
    _lines(job / "progress.jsonl", [
        {"at": "2026-11-06T10:01:00", "step": "design", "attempt": 0, "ok": True, "note": ""},
        {"at": "2026-11-06T10:05:00", "step": "look", "attempt": 2, "ok": False, "note": "화면 대조 지적: FIX\n고양이 자세"},
        {"at": "2026-11-06T10:09:00", "step": "look", "attempt": 3, "ok": False, "note": "화면 대조 지적: FIX\n고양이 자세가 여전히"},
        {"at": "2026-11-06T10:10:00", "step": "qa", "attempt": 3, "ok": False, "note": "QA 실패: test_cat"},
        {"at": "2026-11-06T10:11:00", "step": "give_up", "attempt": 3, "ok": False, "note": "QA 실패: test_cat"},
        {"at": "2026-11-06T10:20:00", "step": "submit", "attempt": 3, "ok": None, "note": "gave_up"},
    ])
    (job / "meta.json").write_text(json.dumps({"branch": "job/job-8", "base_main": "abc", "repo": str(tmp_path / "없는 저장소")}), encoding="utf-8")
    return d


def test_판단_자료에_원본_촬영_이유_파일이_있다(tmp_path, home):
    _judge_world(tmp_path, home)
    got = _client(tmp_path).get("/automation/jobs/job-8/judge", headers=H).json()
    assert (got["number"], got["branch"], got["refs"], got["attempt"], got["shots"], got["before"]) == (8, "job/job-8", ["orig.png"], 3, ["office.png"], ["office.png"])
    assert [(r["label"], r["attempt"]) for r in got["reasons"]] == [("화면 대조", 3), ("인수 시험", 3)]     # 같은 첫 줄은 마지막 하나만
    assert got["can_decide"] is True and got["skipped_after"] == [9] and got["files"] == []
    assert got["target"] == "auto/r2" and got["compare_url"] == "https://github.com/me/repo/compare/auto/r2...job/job-8"


def test_방향이_도는_중이면_결정할_수_없다(tmp_path, home):
    _judge_world(tmp_path, home, status="running")
    got = _client(tmp_path).get("/automation/jobs/job-8/judge", headers=H).json()
    assert got["can_decide"] is False and got["why_not"] == "방향이 끝난 뒤에 합칠 수 있어요"


def test_화면_기준이_없는_이슈도_판단_자료를_준다(tmp_path, home):
    _judge_world(tmp_path, home, spec=False)
    got = _client(tmp_path).get("/automation/jobs/job-8/judge", headers=H).json()
    assert got["refs"] == [] and got["shots"] == [] and got["attempt"] is None and got["reasons"]


def test_판단_그림은_이름_규칙과_폴더_밖을_막는다(tmp_path, home):
    _judge_world(tmp_path, home)
    c = _client(tmp_path)
    assert c.get("/automation/jobs/job-8/images/ref/..%2Fx.png", headers=H).status_code == 404
    assert c.get("/automation/jobs/job-8/images/ref/nope.png", headers=H).status_code == 404
    ok = c.get("/automation/jobs/job-8/images/shot/office.png", headers=H)
    assert ok.status_code == 200 and ok.headers["content-type"] == "image/png" and ok.content.endswith(b"shots/a3")
    assert c.get("/automation/jobs/job-8/images/before/office.png", headers=H).content.endswith(b"before-abc1234")
    assert c.get("/automation/jobs/job-8/images/ref/orig.png", headers=H).content == b"\x89PNG ref"
    assert c.get("/automation/jobs/job-8/images/other/office.png", headers=H).status_code in (404, 422)


class JudgeGh(FakeGh):
    def __init__(self, fail=False, **kw):
        super().__init__(**kw)
        self.fail = fail

    def pr_create(self, slug, head, base, title, body):
        if self.fail:
            raise RuntimeError("gh 실패: 로그인 안 됨")
        self.calls.append(("create", slug, head, base, title, body))
        return "https://github.com/me/repo/pull/99"

    def delete_branch(self, slug, name):
        if self.fail:
            raise RuntimeError("gh 실패: 로그인 안 됨")
        self.calls.append(("delete", slug, name))


def test_이대로_합치기는_통합_브랜치로_PR_을_열고_기록한다(tmp_path, home):
    _judge_world(tmp_path, home)
    gh = JudgeGh()
    r = _client(tmp_path, gh=gh).post("/automation/jobs/job-8/judge", json={"decision": "merge"}, headers=H)
    assert r.status_code == 200 and r.json()["pr"] == "https://github.com/me/repo/pull/99" and r.json()["decision"] == "merge"
    _, slug, head, base, title, body = gh.calls[-1]
    assert (slug, head, base) == ("me/repo", "job/job-8", "auto/r2") and title.startswith("[사람 판단] #8")
    assert body.splitlines()[0] == "사람이 허용 범위로 판단해 합침 · 인수 시험 또는 화면 대조는 실패한 상태"
    assert [x["decision"] for x in view.read_lines(home / "job-8" / "judge.jsonl")] == ["merge"]


def test_main_PR_이_병합됐으면_main_으로_연다(tmp_path, home):
    _judge_world(tmp_path, home)
    (home / "runs" / "r2" / "merge.json").write_text(json.dumps({"method": "merge"}), encoding="utf-8")
    gh = JudgeGh()
    _client(tmp_path, gh=gh).post("/automation/jobs/job-8/judge", json={"decision": "merge"}, headers=H)
    assert gh.calls[-1][3] == "main"


def test_버리기는_원격_브랜치를_지우고_기록한다(tmp_path, home):
    _judge_world(tmp_path, home)
    gh = JudgeGh()
    r = _client(tmp_path, gh=gh).post("/automation/jobs/job-8/judge", json={"decision": "discard"}, headers=H)
    assert r.status_code == 200 and gh.calls[-1] == ("delete", "me/repo", "job/job-8") and r.json()["pr"] is None


def test_도는_중에는_결정을_거절한다(tmp_path, home):
    _judge_world(tmp_path, home, status="running")
    r = _client(tmp_path, gh=JudgeGh()).post("/automation/jobs/job-8/judge", json={"decision": "merge"}, headers=H)
    assert r.status_code == 409 and "방향이 끝난 뒤" in r.json()["detail"] and not (home / "job-8" / "judge.jsonl").exists()


def test_이미_결정했으면_지난_결정을_돌려준다(tmp_path, home):
    _judge_world(tmp_path, home)
    gh = JudgeGh()
    c = _client(tmp_path, gh=gh)
    first = c.post("/automation/jobs/job-8/judge", json={"decision": "merge"}, headers=H).json()
    calls = len(gh.calls)
    again = c.post("/automation/jobs/job-8/judge", json={"decision": "discard"}, headers=H)
    assert again.status_code == 200 and again.json() == first and len(gh.calls) == calls


def test_gh_가_실패하면_502_이고_기록하지_않는다(tmp_path, home):
    _judge_world(tmp_path, home)
    r = _client(tmp_path, gh=JudgeGh(fail=True)).post("/automation/jobs/job-8/judge", json={"decision": "merge"}, headers=H)
    assert r.status_code == 502 and "로그인" in r.json()["detail"] and not (home / "job-8" / "judge.jsonl").exists()


def test_모르는_결정은_거절한다(tmp_path, home):
    _judge_world(tmp_path, home)
    assert _client(tmp_path, gh=JudgeGh()).post("/automation/jobs/job-8/judge", json={"decision": "maybe"}, headers=H).status_code == 422


def test_기록_탭에_사람이_합친_포기를_센다(tmp_path, home):
    _judge_world(tmp_path, home)
    _client(tmp_path, gh=JudgeGh()).post("/automation/jobs/job-8/judge", json={"decision": "merge"}, headers=H)
    assert view.history(home)["totals"]["human_merged"] == 1


# ---------- 최종 검토 고침 ----------

def test_통합_PR_이_없는_묶음이면_main_으로_연다(tmp_path, home):
    """최종 검토 1: 합친 이슈가 0개인 묶음은 통합 브랜치를 올리지 않아 그리로 PR 을 열면 늘 실패했다."""
    _judge_world(tmp_path, home)
    path = home / "runs" / "r2" / "run.json"
    run = json.loads(path.read_text(encoding="utf-8"))
    run["integration"]["pr"] = None
    path.write_text(json.dumps(run), encoding="utf-8")
    d = view.direction_of(home, run)
    d.data["chunks"][0]["pr_url"] = None
    d.save()
    assert view.judge(home, "job-8")["target"] == "main"


class GoneGh(JudgeGh):
    def delete_branch(self, slug, name):
        raise RuntimeError("gh 실패: Reference does not exist (HTTP 422)")


class ExistsGh(JudgeGh):
    def pr_create(self, slug, head, base, title, body):
        raise RuntimeError("gh 실패: a pull request for branch \"job/job-8\" into branch \"auto/r2\" already exists")

    def pr_find(self, slug, head):
        self.calls.append(("find", slug, head))
        return "https://github.com/me/repo/pull/77"


def test_이미_지워진_브랜치를_버리면_성공으로_기록한다(tmp_path, home):
    """최종 검토 2: 사람이 먼저 지운 브랜치는 DELETE 가 422 라 영원히 502 였다."""
    _judge_world(tmp_path, home)
    r = _client(tmp_path, gh=GoneGh()).post("/automation/jobs/job-8/judge", json={"decision": "discard"}, headers=H)
    assert r.status_code == 200 and r.json()["decision"] == "discard"


def test_이미_열린_PR_이_있으면_그_주소를_기록한다(tmp_path, home):
    _judge_world(tmp_path, home)
    gh = ExistsGh()
    r = _client(tmp_path, gh=gh).post("/automation/jobs/job-8/judge", json={"decision": "merge"}, headers=H)
    assert r.status_code == 200 and r.json()["pr"] == "https://github.com/me/repo/pull/77" and ("find", "me/repo", "job/job-8") in gh.calls


def test_멈춘_방향은_끝난_것으로_보지_않는다(tmp_path, home):
    """최종 검토 3: 멈춘 방향은 «이어 가기»로 같은 브랜치를 다시 쓴다. 그 사이 사람이 합치면 실행기가 멈춘다."""
    _judge_world(tmp_path, home, status="stopped")
    got = view.judge(home, "job-8")
    assert got["can_decide"] is False and got["why_not"] == "방향이 끝난 뒤에 합칠 수 있어요"


def test_작업_브랜치가_아니거나_저장소를_모르면_정하지_않는다(tmp_path, home):
    """최종 검토 5: meta 의 브랜치가 job/ 가 아니거나 저장소 이름이 비면 엉뚱한 브랜치 · 저장소를 건드릴 수 있었다."""
    _judge_world(tmp_path, home)
    meta = home / "job-8" / "meta.json"
    meta.write_text(json.dumps({"branch": "main", "base_main": "abc", "repo": str(tmp_path)}), encoding="utf-8")
    gh = JudgeGh()
    r = _client(tmp_path, gh=gh).post("/automation/jobs/job-8/judge", json={"decision": "discard"}, headers=H)
    assert r.status_code == 409 and "작업 브랜치" in r.json()["detail"] and gh.calls == []
    meta.write_text(json.dumps({"branch": "job/job-8", "base_main": "abc", "repo": str(tmp_path)}), encoding="utf-8")
    path = home / "runs" / "r2" / "run.json"
    run = json.loads(path.read_text(encoding="utf-8"))
    run["repo"] = ""
    path.write_text(json.dumps(run), encoding="utf-8")
    r = _client(tmp_path, gh=gh).post("/automation/jobs/job-8/judge", json={"decision": "merge"}, headers=H)
    assert r.status_code == 409 and gh.calls == []


def test_실행_화면은_지난_실행_전체를_훑지_않는다(tmp_path, home, monkeypatch):
    """11/11: run_view 는 «다른 실행의 확인 대기» 줄을 받자마자 버린다. 그 줄을 만들려고 지난 실행 전체를 훑으면
    «내가 할 일» 세기가 실행마다 되풀이돼 요약 읽기가 3초 걸렸다."""
    from agent_host.jobs import reading

    def boom(*_a, **_k):
        raise AssertionError("지난 실행 전체를 훑었다")

    _client(tmp_path)
    monkeypatch.setattr(reading, "_waiting_elsewhere", boom)
    shown = view.run_view(home, "r2")
    assert [i["number"] for i in shown["issues"]] == [7, 8, 9]
