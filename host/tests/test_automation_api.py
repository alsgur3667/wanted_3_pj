"""자동화 작업 읽기 API. 로컬 호스트에서만 켜고, 기록을 고치지 않는다."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from agent_host.api import create_app
from agent_host.llm import FakeLLM

HOST = Path(__file__).resolve().parent.parent
H = {"X-Agent-Host": "1"}


def _lines(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


@pytest.fixture
def home(tmp_path, monkeypatch):
    folder = tmp_path / "jobs"
    monkeypatch.setenv("AGENT_JOBS_DIR", str(folder))
    run = folder / "runs" / "r1"
    run.mkdir(parents=True)
    (run / "run.json").write_text(json.dumps({"id": "r1", "repo": "me/repo", "status": "done", "started_at": "2026-11-06T10:00:00",
                                              "jobs": {"7": "job-7"}, "titles": {"7": "성운"}}, ensure_ascii=False), encoding="utf-8")
    (run / "report.md").write_text("# 보고서\n", encoding="utf-8")
    _lines(folder / "job-7" / "progress.jsonl", [{"at": "2026-11-06T10:00:00", "step": "submit", "attempt": 1, "ok": None, "note": "done"}])
    _lines(folder / "job-7" / "calls.jsonl", [{"call": 1, "step": "implement", "turns": 2, "sec": 3, "ok": True}])
    _lines(folder / "job-7" / "tools.jsonl", [{"tool": "Read", "target": "a.py", "event": "start"}])
    _lines(folder / "job-7" / "problems.jsonl", [{"kind": "review_fix", "step": "review", "attempt": 1, "summary": "고쳐라"}])
    (folder / "job-7" / "prompts").mkdir()
    (folder / "job-7" / "prompts" / "1.txt").write_text("구현해라", encoding="utf-8")
    (folder / "job-7" / "transcript").mkdir()
    (folder / "job-7" / "transcript" / "1.jsonl").write_text('{"type":"system"}\n', encoding="utf-8")
    (folder / ".job-key").write_bytes(b"secret")
    (folder / ".job-private").mkdir()
    return folder


def _client(tmp_path, **kw):
    return TestClient(create_app(HOST, FakeLLM([]), tmp_path / "t.db", **kw), base_url="http://127.0.0.1")


def test_요약(tmp_path, home):
    got = _client(tmp_path).get("/automation/summary", headers=H).json()
    # 끝난(합친) 이슈는 사람이 볼 것이 아니다. 11/08 «내가 볼 것 43» 은 끝난 이슈를 확인 대기로 셌다
    assert got == {"running": 0, "waiting": 0, "latest": "r1", "counts": {"merged": 1, "gave_up": 0, "blocked": 0, "skipped": 0}, "review": False}


def test_실행_목록과_상세(tmp_path, home):
    c = _client(tmp_path)
    assert c.get("/automation/runs", headers=H).json()[0]["id"] == "r1"
    run = c.get("/automation/runs/r1", headers=H).json()
    assert run["issues"][0]["title"] == "성운" and run["has_report"] is True


def test_보고서는_글자로_돌려준다(tmp_path, home):
    got = _client(tmp_path).get("/automation/runs/r1/report", headers=H)
    assert got.status_code == 200 and got.json()["text"] == "# 보고서\n"


def test_작업_상세와_기록(tmp_path, home):
    c = _client(tmp_path)
    assert c.get("/automation/jobs/job-7", headers=H).json()["calls_count"] == 1
    assert c.get("/automation/jobs/job-7/tools?after=0", headers=H).json()["next"] == 1
    assert c.get("/automation/jobs/job-7/tools?after=1", headers=H).json()["rows"] == []
    assert c.get("/automation/jobs/job-7/problems", headers=H).json()[0]["summary"] == "고쳐라"
    assert c.get("/automation/jobs/job-7/calls/1/prompt", headers=H).json()["text"] == "구현해라"
    assert c.get("/automation/jobs/job-7/calls/1/transcript", headers=H).json()["text"] == '{"type":"system"}\n'


@pytest.mark.parametrize("path", ["/automation/runs/없음", "/automation/runs/없음/report", "/automation/jobs/없음", "/automation/jobs/없음/tools",
                                  "/automation/jobs/없음/problems", "/automation/jobs/job-7/calls/9/prompt"])
def test_없는_것은_404(tmp_path, home, path):
    assert _client(tmp_path).get(path, headers=H).status_code == 404


@pytest.mark.parametrize("path", ["/automation/jobs/.job-private", "/automation/jobs/.job-key", "/automation/jobs/..%2F..%2Fx", "/automation/runs/..%2Fjob-7",
                                  "/automation/jobs/.job-private/calls/1/prompt"])
def test_비공개_경로는_읽지_못한다(tmp_path, home, path):
    got = _client(tmp_path).get(path, headers=H)
    assert got.status_code in (400, 404) and "secret" not in got.text


def test_호출_번호가_숫자가_아니면_거절한다(tmp_path, home):
    assert _client(tmp_path).get("/automation/jobs/job-7/calls/x/prompt", headers=H).status_code == 422


def test_서버_호스트에는_경로가_없다(tmp_path, home):
    app = create_app(HOST, FakeLLM([]), tmp_path / "t.db", require_token=True)
    assert not [r.path for r in app.routes if getattr(r, "path", "").startswith("/automation")]
    # 토큰 없이는 경로가 있는지도 알 수 없다
    assert TestClient(app, base_url="http://127.0.0.1").get("/automation/summary", headers=H).status_code in (401, 404)


def test_머리글이_없으면_거절한다(tmp_path, home):
    assert _client(tmp_path).get("/automation/summary").status_code in (401, 403)


def test_보기를_기억한다(tmp_path, home):
    c = _client(tmp_path)
    assert c.get("/automation/view", headers=H).json() == {"view": "a"}
    assert c.put("/automation/view", headers=H, json={"view": "ab"}).status_code == 200
    assert c.get("/automation/view", headers=H).json() == {"view": "ab"}


def test_없는_보기는_거절한다(tmp_path, home):
    assert _client(tmp_path).put("/automation/view", headers=H, json={"view": "c"}).status_code == 422


def test_배치를_기억한다(tmp_path, home):
    c = _client(tmp_path)
    assert c.get("/automation/office-layout", headers=H).json() == {"layout": "a"}
    assert c.put("/automation/office-layout", headers=H, json={"layout": "b"}).status_code == 200
    assert c.get("/automation/office-layout", headers=H).json() == {"layout": "b"}


def test_없는_배치는_거절한다(tmp_path, home):
    r = _client(tmp_path).put("/automation/office-layout", headers=H, json={"layout": "c"})
    assert r.status_code == 422


def test_배치는_보기를_바꾸지_않는다(tmp_path, home):
    c = _client(tmp_path)
    c.put("/automation/office-layout", headers=H, json={"layout": "b"})
    assert c.get("/automation/view", headers=H).json() == {"view": "a"}
    c.put("/automation/view", headers=H, json={"view": "ab"})
    assert c.get("/automation/office-layout", headers=H).json() == {"layout": "b"}


def test_기록이_없어도_빈_값이다(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_JOBS_DIR", str(tmp_path / "없음"))
    c = _client(tmp_path)
    assert c.get("/automation/summary", headers=H).json() == {"running": 0, "waiting": 0, "latest": None,
                                                               "counts": {"merged": 0, "gave_up": 0, "blocked": 0, "skipped": 0}, "review": False}
    assert c.get("/automation/runs", headers=H).json() == []


# ---------- 11/08 방향 맡기기 ----------

import subprocess  # noqa: E402

from agent_host.jobs.direction import Direction  # noqa: E402

SETTINGS = {"mode": "confirm", "approve": "first", "pr_unit": "chief", "parallel": 2, "models": {}}


class Launch:
    def __init__(self):
        self.calls, self.state = [], "dead"

    def __call__(self, d):
        self.calls.append(d.id)
        return 99

    def alive(self, d):
        return self.state


@pytest.fixture
def gitrepo(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=r, check=True)
    subprocess.run(["git", "remote", "add", "origin", "https://github.com/me/repo.git"], cwd=r, check=True)
    return r


def _dclient(tmp_path, launch):
    return _client(tmp_path, automation_launch=launch, automation_alive=launch.alive, automation_me=lambda: "me")


def test_repos_register_and_options(tmp_path, home, gitrepo):
    c = _dclient(tmp_path, Launch())
    assert c.post("/automation/repos", json={"path": str(gitrepo)}, headers=H).json() == {"path": str(gitrepo), "slug": "me/repo"}
    assert c.post("/automation/repos", json={"path": str(tmp_path)}, headers=H).status_code == 422
    got = c.get("/automation/options", headers=H).json()
    assert got["repos"][0]["slug"] == "me/repo" and "chief" in got["roles"] and got["bundles"]["권장"]["chief"] == "opus"


def test_저장소_목록은_폴더가_있는지_알린다(tmp_path, home, gitrepo):
    """11/12: 옮겨졌거나 지워진 폴더는 «목록 관리» 창에서 빨간 문장으로 알린다."""
    c = _dclient(tmp_path, Launch())
    c.post("/automation/repos", json={"path": str(gitrepo)}, headers=H)
    assert c.get("/automation/options", headers=H).json()["repos"][0]["exists"] is True
    import shutil
    shutil.rmtree(gitrepo, ignore_errors=True)
    assert c.get("/automation/options", headers=H).json()["repos"][0]["exists"] is False


def test_저장소를_목록에서_뺀다(tmp_path, home, gitrepo):
    """기록만 지운다. 폴더는 그대로 둔다(11/12)."""
    c = _dclient(tmp_path, Launch())
    c.post("/automation/repos", json={"path": str(gitrepo)}, headers=H)
    r = c.request("DELETE", "/automation/repos", json={"path": str(gitrepo)}, headers=H)
    assert r.status_code == 200 and r.json() == {"repos": []}
    assert c.get("/automation/options", headers=H).json()["repos"] == []
    assert gitrepo.is_dir()
    assert c.request("DELETE", "/automation/repos", json={"path": str(gitrepo)}, headers=H).json() == {"repos": []}


def test_start_direction_creates_and_launches(tmp_path, home, gitrepo):
    launch = Launch()
    c = _dclient(tmp_path, launch)
    r = c.post("/automation/directions", json={"repo_path": str(gitrepo), "text": "성운을 사실적으로", "settings": SETTINGS, "refs": []}, headers=H)
    assert r.status_code == 200
    did = r.json()["id"]
    assert launch.calls == [did]
    d = Direction.load(home, did)
    assert d.data["slug"] == "me/repo" and d.data["started_by"] == "me"
    listed = c.get("/automation/directions", headers=H).json()
    assert listed[0]["id"] == did and listed[0]["status"] == "planning"


@pytest.mark.parametrize("body", [
    {"text": "", "settings": SETTINGS},
    {"text": "x", "settings": {**SETTINGS, "mode": "maybe"}},
    {"text": "x", "settings": {**SETTINGS, "parallel": 9}},
    {"text": "x", "settings": SETTINGS, "refs": ["C:/없는/파일.js"]},
])
def test_start_direction_rejects_bad_input(tmp_path, home, gitrepo, body):
    c = _dclient(tmp_path, Launch())
    assert c.post("/automation/directions", json={"repo_path": str(gitrepo), "refs": [], **body}, headers=H).status_code == 422


def _waiting(home, gitrepo, kind="approval"):
    d = Direction.create(home, gitrepo, "me/repo", "방향", SETTINGS, [], "me")
    d.data["chunks"] = [{"n": 1, "title": "t", "goal": "g", "done_when": "d", "result": None}]
    d.data["issues"] = [{"key": "a", "chunk": 1, "title": "가", "body": "## 만들 것\nx\n\n## 확인 방법\ny", "after": [], "number": None, "body_hash": None,
                         "retry_of": None, "state": "planned"}]
    d.data["current"] = 1
    d.wait_for(kind, {"chunk": 1, "proposal": "p", "reason": "r"})
    return d


def test_detail_shows_wait_card_and_alive(tmp_path, home, gitrepo):
    d = _waiting(home, gitrepo)
    got = _dclient(tmp_path, Launch()).get(f"/automation/directions/{d.id}", headers=H).json()
    assert got["wait"]["kind"] == "approval" and got["alive"] == "dead" and got["issues"][0]["title"] == "가"
    assert _dclient(tmp_path, Launch()).get("/automation/directions/없음", headers=H).status_code == 404


def test_방향_상세에_지금_단계가_있다(tmp_path, home, gitrepo):
    d = _waiting(home, gitrepo)
    d.data["status"] = "running"
    d.set_phase("checking")
    got = _dclient(tmp_path, Launch()).get(f"/automation/directions/{d.id}", headers=H).json()
    assert got["phase"]["kind"] == "checking"


def test_approve_applies_and_relaunches(tmp_path, home, gitrepo):
    d, launch = _waiting(home, gitrepo), Launch()
    c = _dclient(tmp_path, launch)
    issues = [{"key": "a", "title": "고친 제목", "body": "## 만들 것\nx\n\n## 확인 방법\ny", "after": []}]
    assert c.post(f"/automation/directions/{d.id}/approve", json={"chunk": 1, "issues": issues}, headers=H).status_code == 200
    assert Direction.load(home, d.id).data["issues"][0]["title"] == "고친 제목" and launch.calls == [d.id]
    assert c.post(f"/automation/directions/{d.id}/approve", json={"chunk": 1, "issues": issues}, headers=H).status_code == 409


def test_choice_and_replan(tmp_path, home, gitrepo):
    d, launch = _waiting(home, gitrepo, "switch"), Launch()
    c = _dclient(tmp_path, launch)
    assert c.post(f"/automation/directions/{d.id}/choice", json={"choice": "maybe", "note": ""}, headers=H).status_code == 422
    assert c.post(f"/automation/directions/{d.id}/choice", json={"choice": "alternative", "note": "좋다"}, headers=H).status_code == 200
    assert "p" in Direction.load(home, d.id).data["added"][-1]["text"] and launch.calls == [d.id]
    d2 = _waiting(home, gitrepo)
    assert c.post(f"/automation/directions/{d2.id}/replan", json={"note": "더 잘게"}, headers=H).status_code == 200


def test_resume_rejects_live_runner_and_stop_writes_file(tmp_path, home, gitrepo):
    d, launch = _waiting(home, gitrepo), Launch()
    launch.state = "running"
    c = _dclient(tmp_path, launch)
    assert c.post(f"/automation/directions/{d.id}/resume", headers=H).status_code == 409
    assert c.post(f"/automation/directions/{d.id}/approve", json={"chunk": 1, "issues": []}, headers=H).status_code == 409
    assert c.post(f"/automation/directions/{d.id}/stop", json={"when": "after_step"}, headers=H).status_code == 200
    assert (d.dir / "stop").read_text(encoding="utf-8") == "after_step"
    assert c.post(f"/automation/directions/{d.id}/pr-unit", json={"unit": "end"}, headers=H).status_code == 200
    assert (d.dir / "pr_unit_next").read_text(encoding="utf-8") == "end"
    launch.state = "dead"
    assert c.post(f"/automation/directions/{d.id}/resume", headers=H).status_code == 200
    assert not (d.dir / "stop").exists() and launch.calls == [d.id]


def test_concurrent_resume_launches_once(tmp_path, home, gitrepo):
    import threading
    import time as _t
    d = _waiting(home, gitrepo)

    class Slow(Launch):
        def __call__(self, dd):
            _t.sleep(0.3)
            self.state = "running"
            return super().__call__(dd)
    launch = Slow()
    c = _dclient(tmp_path, launch)
    codes = []
    threads = [threading.Thread(target=lambda: codes.append(c.post(f"/automation/directions/{d.id}/resume", headers=H).status_code)) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(codes) == [200, 409] and len(launch.calls) == 1


# ---------- 11/11 작업 묶음 대기열 ----------

class Spawn:
    def __init__(self):
        self.calls = []

    def __call__(self, home, slug, repo):
        self.calls.append((slug, repo))
        return 4242


def test_호스트가_켜지면_죽은_실행기의_대기열을_되살린다(tmp_path, home):
    from agent_host.jobs.repo_queue import add_bundle, read_queue, take_next
    add_bundle(home, "me/repo", "C:/repo", [{"number": 68, "title": "t", "body_hash": "h"}], {}, 1)
    take_next(home, "me/repo")
    spawn = Spawn()
    _client(tmp_path, automation_spawn_queue=spawn, automation_revive=True)
    assert spawn.calls == [("me/repo", "C:/repo")] and read_queue(home, "me/repo")[0]["state"] == "waiting"


def _alive_runner(home, slug):
    import os
    import time as _t
    from agent_host.jobs.records import _process_started
    from agent_host.jobs.repo_queue import runner_path
    runner_path(home, slug).parent.mkdir(parents=True, exist_ok=True)
    runner_path(home, slug).write_text(json.dumps({"pid": os.getpid(), "pid_started": _process_started(os.getpid()), "beat_at": _t.time()}),
                                       encoding="utf-8")


def _qclient(tmp_path, spawn):
    return _client(tmp_path, automation_spawn_queue=spawn, automation_me=lambda: "me", automation_revive=True)


def test_방향을_시작하면_대기열에_넣고_실행기를_띄운다(tmp_path, home, gitrepo):
    from agent_host.jobs.repo_queue import read_queue
    spawn = Spawn()
    r = _qclient(tmp_path, spawn).post("/automation/directions", json={"repo_path": str(gitrepo), "text": "성운", "settings": SETTINGS, "refs": []}, headers=H)
    assert r.status_code == 200 and r.json()["started"] is True and r.json()["ahead"] == []
    rows = read_queue(home, "me/repo")
    assert rows[0]["kind"] == "direction" and rows[0]["direction"] == r.json()["id"] and spawn.calls == [("me/repo", str(gitrepo))]


def test_바쁜_저장소에서_시작하면_뒤에_선다(tmp_path, home, gitrepo):
    from agent_host.jobs.repo_queue import add_bundle, take_next
    add_bundle(home, "me/repo", str(gitrepo), [{"number": 68, "title": "t", "body_hash": "h"}], {}, 1)
    take_next(home, "me/repo")
    spawn = Spawn()
    c = _qclient(tmp_path, spawn)
    r = c.post("/automation/directions", json={"repo_path": str(gitrepo), "text": "성운", "settings": SETTINGS, "refs": []}, headers=H)
    assert r.json()["started"] is False and r.json()["ahead"][0]["kind"] == "bundle" and r.json()["ahead"][0]["issues"] == 1


def test_다른_묶음이_도는_중에_결정하면_방향이_맨_앞에_선다(tmp_path, home, gitrepo):
    from agent_host.jobs.repo_queue import add_bundle, add_direction, pause_direction, read_queue, take_next
    d = _waiting(home, gitrepo)
    a = add_bundle(home, "me/repo", str(gitrepo), [{"number": 68, "title": "t", "body_hash": "h"}], {}, 1)
    b = add_bundle(home, "me/repo", str(gitrepo), [{"number": 69, "title": "t", "body_hash": "h"}], {}, 1)
    add_direction(home, "me/repo", str(gitrepo), d.id)
    pause_direction(home, "me/repo", d.id)
    take_next(home, "me/repo")
    _alive_runner(home, "me/repo")     # a 를 돌리는 실행기가 살아 있다
    c = _qclient(tmp_path, Spawn())
    issues = [{"key": "a", "title": "가", "body": "## 만들 것\nx\n\n## 확인 방법\ny", "after": []}]
    assert c.post(f"/automation/directions/{d.id}/approve", json={"chunk": 1, "issues": issues}, headers=H).status_code == 200
    rows = read_queue(home, "me/repo")
    assert [r["id"] for r in rows][0] == a["id"] and rows[0]["state"] == "running"
    assert rows[1]["direction"] == d.id and rows[1]["state"] == "waiting" and rows[2]["id"] == b["id"]


def test_예전_방향을_대기열로_옮긴다(tmp_path, home, gitrepo):
    from agent_host.jobs.repo_queue import read_queue
    d = _waiting(home, gitrepo)
    done = Direction.create(home, gitrepo, "me/repo", "끝난 방향", SETTINGS, [], "me")
    done.set_status("done")
    _qclient(tmp_path, Spawn())
    rows = read_queue(home, "me/repo")
    assert [(r["direction"], r["state"]) for r in rows] == [(d.id, "decision")]


def test_결정_대기_방향을_멈추면_대기열에서_빠진다(tmp_path, home, gitrepo):
    from agent_host.jobs.repo_queue import read_queue
    d = _waiting(home, gitrepo)
    c = _qclient(tmp_path, Spawn())
    assert c.post(f"/automation/directions/{d.id}/stop", json={"when": "after_step"}, headers=H).status_code == 200
    assert read_queue(home, "me/repo") == [] and Direction.load(home, d.id).data["status"] == "stopped"


def test_시험용_앱은_켜질_때_대기열을_되살리지_않는다(tmp_path, home, gitrepo):
    """최종 검토 1: 시험이 create_app 을 만들 때 실제 실행기를 띄우지 않게 한다. 되살리기는 실제 호스트 진입점만 켠다."""
    from agent_host.jobs.repo_queue import add_bundle, read_queue, take_next
    add_bundle(home, "me/repo", "C:/repo", [{"number": 68, "title": "t", "body_hash": "h"}], {}, 1)
    take_next(home, "me/repo")
    d = Direction.create(home, gitrepo, "me/repo", "방향", SETTINGS, [], "me")
    spawn = Spawn()
    _client(tmp_path, automation_spawn_queue=spawn)
    assert spawn.calls == [] and read_queue(home, "me/repo")[0]["state"] == "running"
    assert all(r["kind"] != "direction" for r in read_queue(home, "me/repo")), d.id


def test_시험은_실제_작업_기록_폴더를_쓰지_않는다():
    import os
    from agent_host.jobs.records import jobs_home
    real = os.path.join(os.environ.get("LOCALAPPDATA", ""), "AgentHost")
    assert not str(jobs_home()).startswith(real)


def test_연출_설정을_기억한다(tmp_path, home):
    c = _client(tmp_path)
    assert c.get("/automation/office-motion", headers=H).json() == {"motion": "on"}
    assert c.put("/automation/office-motion", json={"motion": "off"}, headers=H).json() == {"motion": "off"}
    assert c.get("/automation/office-motion", headers=H).json() == {"motion": "off"}
    assert c.put("/automation/office-motion", json={"motion": "maybe"}, headers=H).status_code == 422
