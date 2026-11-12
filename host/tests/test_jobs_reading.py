"""기록 읽기: 손으로 만든 기록 폴더로 화면에 줄 값을 본다. 실행 상태는 고치지 않는다."""

from __future__ import annotations

import json
import os

import pytest

from agent_host.jobs import reading

NOW_PID = os.getpid()


def _lines(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def _run(home, run_id="r1", status="running", pid=NOW_PID, jobs=None, titles=None):
    folder = home / "runs" / run_id
    folder.mkdir(parents=True, exist_ok=True)
    data = {"id": run_id, "repo": "me/repo", "status": status, "pid": pid, "pid_started": None, "started_at": "2026-11-06T10:00:00",
            "heartbeat": "2026-11-06T10:05:00", "ended_at": None if status == "running" else "2026-11-06T11:00:00",
            "jobs": jobs or {}, "titles": titles or {}}
    (folder / "run.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return folder / "run.json"


def _submit(home, job, status="done", decided=False):
    rows = [{"at": "2026-11-06T10:00:00", "step": "design", "attempt": 0, "ok": True, "note": ""},
            {"at": "2026-11-06T10:30:00", "step": "submit", "attempt": 1, "ok": None, "note": status}]
    if decided:
        rows.append({"at": "2026-11-06T12:00:00", "step": "decision", "attempt": 1, "ok": None, "note": "approve"})
    _lines(home / job / "progress.jsonl", rows)


def _span(step, event, kind="call", at="2026-11-06T10:01:00"):
    return {"at": at, "span_id": f"call-{step}", "kind": kind, "name": step, "event": event}


def test_도는_실행과_확인_대기를_센다(tmp_path):
    _run(tmp_path, "r1", jobs={"1": "job-1"})
    _run(tmp_path, "r0", status="done", jobs={"2": "job-2", "3": "job-3", "4": "job-4"})
    _submit(tmp_path, "job-2")
    _submit(tmp_path, "job-3", status="gave_up")
    _submit(tmp_path, "job-4", decided=True)
    got = reading.summary(tmp_path)
    assert got["running"] == 1 and got["waiting"] == 2 and got["latest"] == "r1"


def test_죽은_실행은_파일을_고치지_않고_멈춤으로_계산한다(tmp_path):
    path = _run(tmp_path, pid=999999)
    before = path.read_text(encoding="utf-8")
    run = reading.run_detail(tmp_path, "r1")
    assert run["status"] == "running" and run["alive"] is False
    assert reading.summary(tmp_path)["running"] == 0
    assert path.read_text(encoding="utf-8") == before


def test_시작_시각이_다른_프로세스는_죽은_것이다(tmp_path):
    path = _run(tmp_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["pid_started"] = 1
    path.write_text(json.dumps(data), encoding="utf-8")
    if os.name == "nt":
        assert reading.run_detail(tmp_path, "r1")["alive"] is False


@pytest.mark.parametrize("bad", ["../x", ".job-private", "a/b", "a\\b", "", "checkpoints.db", ".job-key"])
def test_번호에_경로_글자가_있으면_없는_것으로_본다(tmp_path, bad):
    (tmp_path / ".job-private").mkdir()
    assert reading.run_detail(tmp_path, bad) is None
    assert reading.job_detail(tmp_path, bad) is None
    assert reading.call_text(tmp_path, bad, 1, "prompt") is None


def test_이슈_줄에_제목과_단계가_있다(tmp_path):
    _run(tmp_path, jobs={"7": "job-7"}, titles={"7": "성운을 그린다"})
    _lines(tmp_path / "job-7" / "progress.jsonl", [{"at": "2026-11-06T10:00:00", "step": "design", "attempt": 0, "ok": True, "note": ""},
                                                   {"at": "2026-11-06T10:02:00", "step": "acceptance", "attempt": 0, "ok": True, "note": ""}])
    _lines(tmp_path / "job-7" / "spans.jsonl", [_span("implement", "start")])
    issue = reading.run_detail(tmp_path, "r1")["issues"][0]
    assert issue["number"] == 7 and issue["title"] == "성운을 그린다" and issue["job"] == "job-7"
    assert issue["done_steps"] == ["design", "acceptance"] and issue["current"]["step"] == "implement" and issue["state"] == "running"


def test_호출이_닫혀_있으면_지금_호출은_없다(tmp_path):
    _lines(tmp_path / "j" / "spans.jsonl", [_span("design", "start"), _span("design", "end")])
    assert reading.job_detail(tmp_path, "j")["current"] is None


def test_지금_도구를_마지막_시작_줄에서_읽는다(tmp_path):
    _lines(tmp_path / "j" / "spans.jsonl", [_span("implement", "start")])
    _lines(tmp_path / "j" / "tools.jsonl", [
        {"at": "t", "call": 3, "step": "implement", "tool": "Read", "target": "a.py", "event": "start"},
        {"at": "t", "call": 3, "step": "implement", "tool": "Read", "event": "end"},
        {"at": "t", "call": 3, "step": "implement", "tool": "Edit", "target": "web/space.js", "event": "start"}])
    assert reading.job_detail(tmp_path, "j")["now"] == "web/space.js 고치는 중"


@pytest.mark.parametrize("tool,target,want", [("Read", "a.py", "a.py 읽는 중"), ("Grep", "x", "x 읽는 중"), ("Bash", "pytest -q", "명령 실행 중"),
                                              ("Write", "b.py", "b.py 고치는 중"), ("Skill", "", "Skill 쓰는 중")])
def test_도구_종류별_글자(tool, target, want):
    assert reading.describe_tool(tool, target) == want


def test_비공개_단계는_세부를_감춘다(tmp_path):
    _lines(tmp_path / "j" / "spans.jsonl", [_span("acceptance", "start")])
    _lines(tmp_path / "j" / "calls.jsonl", [{"call": 2, "step": "acceptance", "ok": True}])
    detail = reading.job_detail(tmp_path, "j")
    assert detail["now"] == "시험 작성 중(세부는 끝난 뒤 공개)"
    assert reading.call_text(tmp_path, "j", 2, "prompt") == {"hidden": True, "text": "", "truncated": False}


def test_공개된_뒤에는_비공개_호출도_읽는다(tmp_path):
    _lines(tmp_path / "j" / "calls.jsonl", [{"call": 2, "step": "acceptance", "ok": True}])
    (tmp_path / "j" / "prompts").mkdir(parents=True)
    (tmp_path / "j" / "prompts" / "2.txt").write_text("시험을 써라", encoding="utf-8")
    assert reading.call_text(tmp_path, "j", 2, "prompt")["text"] == "시험을 써라"


def test_도구_기록은_after_뒤만_돌려주고_반쯤_쓴_줄을_세지_않는다(tmp_path):
    path = tmp_path / "j" / "tools.jsonl"
    _lines(path, [{"tool": f"T{i}", "event": "start"} for i in range(3)])
    with path.open("a", encoding="utf-8") as f:
        f.write('{"tool": "반쯤')
    got = reading.tools_after(tmp_path, "j", 1)
    assert [r["tool"] for r in got["rows"]] == ["T1", "T2"] and got["next"] == 3
    with path.open("a", encoding="utf-8") as f:
        f.write('"}\n')
    assert reading.tools_after(tmp_path, "j", 3)["next"] == 4


def test_도구_기록은_한_번에_상한까지_준다(tmp_path):
    _lines(tmp_path / "j" / "tools.jsonl", [{"tool": "T", "event": "start"} for _ in range(30)])
    got = reading.tools_after(tmp_path, "j", 0, limit=10)
    assert len(got["rows"]) == 10 and got["next"] == 10


def test_깨진_줄은_건너뛰어도_번호는_센다(tmp_path):
    path = tmp_path / "j" / "tools.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text('{"tool": "A"}\n{깨짐\n{"tool": "B"}\n', encoding="utf-8")
    got = reading.tools_after(tmp_path, "j", 0)
    assert [r["tool"] for r in got["rows"]] == ["A", "B"] and got["next"] == 3


def test_큰_원문은_뒤를_자르고_밝힌다(tmp_path):
    (tmp_path / "j" / "transcript").mkdir(parents=True)
    (tmp_path / "j" / "transcript" / "1.jsonl").write_text("가" * 500, encoding="utf-8")
    got = reading.call_text(tmp_path, "j", 1, "transcript", limit=100)
    assert got["truncated"] is True and len(got["text"]) <= 100


def test_없는_호출은_없다고_돌려준다(tmp_path):
    (tmp_path / "j").mkdir()
    assert reading.call_text(tmp_path, "j", 9, "prompt") is None


def test_문제는_줄이지_않는다(tmp_path):
    text = "가" * 2000
    _lines(tmp_path / "j" / "problems.jsonl", [{"kind": "review_fix", "step": "review", "attempt": 1, "summary": text}])
    assert reading.problems(tmp_path, "j")[0]["summary"] == text


def test_작업_상세의_숫자(tmp_path):
    _lines(tmp_path / "j" / "calls.jsonl", [{"call": 1, "step": "design", "turns": 3, "sec": 10, "input_tokens": 5, "output_tokens": 7, "ok": True},
                                            {"call": 2, "step": "implement", "turns": 4, "sec": 20, "input_tokens": None, "output_tokens": None, "ok": False}])
    _submit(tmp_path, "j")
    got = reading.job_detail(tmp_path, "j")
    assert got["calls_count"] == 2 and got["turns"] == 7 and got["model_sec"] == 30 and got["tokens"] == {"input": 5, "output": 7}
    assert got["status"] == "done" and got["state"] == "waiting" and [c["call"] for c in got["calls"]] == [1, 2]


def test_토큰이_없으면_기록_없음이다(tmp_path):
    _lines(tmp_path / "j" / "calls.jsonl", [{"call": 1, "step": "design", "turns": 3, "sec": 10, "ok": True}])
    assert reading.job_detail(tmp_path, "j")["tokens"] is None


def test_결정한_작업의_상태(tmp_path):
    _submit(tmp_path, "j", decided=True)
    assert reading.job_detail(tmp_path, "j")["state"] == "done"


def test_막힌_작업의_상태(tmp_path):
    _submit(tmp_path, "j", status="needs_info")
    assert reading.job_detail(tmp_path, "j")["state"] == "blocked"


def test_실행_목록은_새것부터_상한까지(tmp_path):
    for name in ("20261106-1", "20261106-3", "20261106-2"):
        _run(tmp_path, name, status="done")
    assert [r["id"] for r in reading.list_runs(tmp_path, limit=2)] == ["20261106-3", "20261106-2"]


def test_빈_폴더는_빈_값이다(tmp_path):
    assert reading.summary(tmp_path / "없음") == {"running": 0, "waiting": 0, "latest": None}
    assert reading.list_runs(tmp_path / "없음") == []


def test_PR_주소를_작업_보고에서_읽는다(tmp_path):
    (tmp_path / "j").mkdir()
    (tmp_path / "j" / "report.md").write_text("# 보고\n\n- 초안 PR: https://example.invalid/pr/9\n", encoding="utf-8")
    assert reading.job_detail(tmp_path, "j")["url"] == "https://example.invalid/pr/9"


def test_PR_이_없으면_주소도_없다(tmp_path):
    (tmp_path / "j").mkdir()
    assert reading.job_detail(tmp_path, "j")["url"] is None


@pytest.mark.parametrize("target,want", [("[가림]\\AppData\\Local\\AgentHost\\job-work\\issue-41\\tree\\tests\\a.py", "tests\\a.py"),
                                         ("C:/x/job-work/i/tree/web/space.js", "web/space.js"),
                                         ("[가림]\\AppData\\Local\\AgentHost\\job-work\\issue-41\\tree", "."),
                                         ("emissionColor|nebulaLook", "emissionColor|nebulaLook"),
                                         ("**/*", "**/*")])
def test_작업_폴더_경로를_짧게_보인다(target, want):
    assert reading.short_target(target) == want


def test_지금_도구는_짧은_경로로_보인다(tmp_path):
    _lines(tmp_path / "j" / "spans.jsonl", [_span("implement", "start")])
    _lines(tmp_path / "j" / "tools.jsonl", [{"tool": "Edit", "target": "C:/x/job-work/j/tree/web/space.js", "event": "start"}])
    assert reading.job_detail(tmp_path, "j")["now"] == "web/space.js 고치는 중"


def test_도구_기록의_대상도_짧게_보인다(tmp_path):
    _lines(tmp_path / "j" / "tools.jsonl", [{"tool": "Read", "target": "C:/x/job-work/j/tree/a.py", "event": "start"}])
    assert reading.tools_after(tmp_path, "j", 0)["rows"][0]["target"] == "a.py"


def test_도는_호출도_호출_목록에_보인다(tmp_path):
    _lines(tmp_path / "j" / "calls.jsonl", [{"call": 1, "step": "design", "ok": True, "turns": 2, "sec": 3}])
    _lines(tmp_path / "j" / "spans.jsonl", [
        {"at": "t", "span_id": "call-1", "kind": "call", "name": "design", "event": "start"},
        {"at": "t", "span_id": "call-1", "kind": "call", "name": "design", "event": "end"},
        {"at": "t", "span_id": "call-2", "kind": "call", "name": "implement", "event": "start", "gen_ai.request.model": "sonnet"}])
    got = reading.job_detail(tmp_path, "j")
    assert [c["call"] for c in got["calls"]] == [1, 2]
    assert got["calls"][1]["running"] is True and got["calls"][1]["step"] == "implement" and got["calls_count"] == 2


def test_도는_비공개_호출은_감춘다(tmp_path):
    _lines(tmp_path / "j" / "spans.jsonl", [{"at": "t", "span_id": "call-2", "kind": "call", "name": "acceptance", "event": "start"}])
    assert reading.call_text(tmp_path, "j", 2, "prompt")["hidden"] is True


def test_끝난_호출의_구간이_깨져도_번호가_겹치지_않는다(tmp_path):
    _lines(tmp_path / "j" / "calls.jsonl", [{"call": 2, "step": "design", "ok": True}])
    _lines(tmp_path / "j" / "spans.jsonl", [{"at": "t", "span_id": "call-2", "kind": "call", "name": "design", "event": "start"}])
    assert len(reading.job_detail(tmp_path, "j")["calls"]) == 1


def test_도는_실행에_연결된_작업은_준비_중으로_보인다(tmp_path):
    _run(tmp_path, jobs={"7": "job-7"}, titles={"7": "성운"})
    (tmp_path / "job-7").mkdir()
    issue = reading.run_detail(tmp_path, "r1")["issues"][0]
    assert issue["state"] == "running" and issue["now"] == "작업 폴더를 준비하는 중"


def test_아직_폴더도_없는_작업도_준비_중이다(tmp_path):
    _run(tmp_path, jobs={"7": "job-7"})
    issue = reading.run_detail(tmp_path, "r1")["issues"][0]
    assert issue["state"] == "running" and issue["now"] == "작업 폴더를 준비하는 중"


def test_죽은_실행의_작업은_준비_중이_아니다(tmp_path):
    _run(tmp_path, pid=999999, jobs={"7": "job-7"})
    (tmp_path / "job-7").mkdir()
    issue = reading.run_detail(tmp_path, "r1")["issues"][0]
    assert issue["state"] == "queued" and issue["now"] == ""


def _event(home, run_id, kind, issue=None, note=""):
    path = home / "runs" / run_id / "events.jsonl"
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"at": "2026-11-06T10:10:00", "kind": kind, "issue": issue, "note": note}) + "\n")


def test_실패하고_넘어간_작업은_움직이지_않고_내가_볼_것이다(tmp_path):
    _run(tmp_path, jobs={"7": "job-7", "8": "job-8"})
    _lines(tmp_path / "job-7" / "progress.jsonl", [{"at": "2026-11-06T10:00:00", "step": "design", "attempt": 0, "ok": True, "note": ""}])
    _lines(tmp_path / "job-8" / "progress.jsonl", [{"at": "2026-11-06T10:11:00", "step": "design", "attempt": 0, "ok": True, "note": ""}])
    _event(tmp_path, "r1", "job_start", 7)
    _event(tmp_path, "r1", "crash", 7, "터졌다")
    _event(tmp_path, "r1", "job_end", 7, "error")
    _event(tmp_path, "r1", "job_start", 8)
    a, b = reading.run_detail(tmp_path, "r1")["issues"]
    assert (a["state"], a["status"], a["current"], a["now"]) == ("blocked", "error", None, "")
    assert b["state"] == "running"


def test_한도를_기다리는_동안_그렇게_보인다(tmp_path):
    _run(tmp_path, jobs={"7": "job-7"})
    _lines(tmp_path / "job-7" / "progress.jsonl", [{"at": "2026-11-06T10:00:00", "step": "design", "attempt": 0, "ok": True, "note": ""}])
    _event(tmp_path, "r1", "job_start", 7)
    _event(tmp_path, "r1", "limit_wait", 7, "1762400000")
    issue = reading.run_detail(tmp_path, "r1")["issues"][0]
    assert issue["state"] == "running" and issue["now"] == reading.LIMIT_WAIT


def test_끊긴_호출은_다음_호출이_시작되면_도는_중이_아니다(tmp_path):
    _lines(tmp_path / "job-7" / "spans.jsonl", [_span("5", "start"), _span("6", "start"), _span("6", "end")])
    (tmp_path / "job-7" / "calls.jsonl").write_text('{"call": 6, "step": "acceptance", "ok": true}\n', encoding="utf-8")
    row = reading.job_detail(tmp_path, "job-7")
    assert row["current"] is None and row["now"] == ""
    cut = next(c for c in row["calls"] if c["call"] == 5)
    assert cut["running"] is False and cut["ok"] is False and cut["error"]


def test_마지막_호출이_닫히지_않았으면_도는_중이다(tmp_path):
    _lines(tmp_path / "job-7" / "spans.jsonl", [_span("5", "start"), _span("5", "end"), _span("6", "start")])
    row = reading.job_detail(tmp_path, "job-7")
    assert row["current"]["step"] == "6"
    assert next(c for c in row["calls"] if c["call"] == 6)["running"] is True


def test_지난_실행의_확인_대기도_목록에_나온다(tmp_path):
    _run(tmp_path, "r2", status="done", jobs={})
    _run(tmp_path, "r1", status="done", jobs={"7": "job-7", "8": "job-8"}, titles={"7": "성운"})
    _submit(tmp_path, "job-7")
    _submit(tmp_path, "job-8", decided=True)
    sm = reading.summary(tmp_path)
    assert sm["latest"] == "r2" and sm["waiting"] == 1
    issues = reading.run_detail(tmp_path, "r2")["issues"]
    assert [(i["number"], i["job"], i["title"], i["state"]) for i in issues] == [(7, "job-7", "성운", "waiting")]


def test_지난_실행_줄에만_elsewhere_표시가_붙는다(tmp_path):
    _run(tmp_path, "r1", status="done", jobs={"5": "job-5"})
    _submit(tmp_path, "job-5")
    _run(tmp_path, "r2", jobs={"7": "job-7", "8": "job-8"})
    issues = reading.run_detail(tmp_path, "r2")["issues"]
    assert [(i["job"], i["elsewhere"]) for i in issues] == [("job-7", False), ("job-8", False), ("job-5", True)]


def test_계획에만_있는_줄도_elsewhere_가_거짓이다(tmp_path):
    _planned(tmp_path, jobs={})
    issues = reading.run_detail(tmp_path, "r1")["issues"]
    assert issues and all(i["elsewhere"] is False for i in issues)


def test_같은_작업을_두_번_세지_않는다(tmp_path):
    _run(tmp_path, "r2", status="done", jobs={"7": "job-7"})
    _run(tmp_path, "r1", status="crashed", jobs={"7": "job-7"})
    _submit(tmp_path, "job-7")
    assert [i["job"] for i in reading.run_detail(tmp_path, "r2")["issues"]] == ["job-7"]


def test_도구가_더_남았는지_알려_준다(tmp_path):
    _lines(tmp_path / "job-7" / "tools.jsonl", [{"id": i, "event": "start"} for i in range(3)])
    assert reading.tools_after(tmp_path, "job-7", 0, limit=2)["more"] is True
    assert reading.tools_after(tmp_path, "job-7", 2, limit=2)["more"] is False


# ---------- 통합 브랜치와 대기 이슈 ----------

def _planned(home, jobs=None, plan=None, integration=None, alive=True):
    _run(home, jobs=jobs or {}, titles={"1": "하나"}, pid=NOW_PID if alive else 999999)
    path = home / "runs" / "r1" / "run.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["plan"] = plan if plan is not None else [{"number": 1, "title": "하나", "after": []}, {"number": 2, "title": "둘", "after": [1]}]
    if integration is not None:
        data["integration"] = integration
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def test_시작_전_이슈가_대기로_앞_이슈와_보인다(tmp_path):
    _planned(tmp_path)
    issues = reading.run_detail(tmp_path, "r1")["issues"]
    assert [(i["number"], i["state"], i["after"]) for i in issues] == [(1, "queued", []), (2, "queued", [1])]
    assert issues[1]["title"] == "둘" and issues[1]["job"] is None


def test_시작한_이슈는_한_번만_보인다(tmp_path):
    (tmp_path / "j1").mkdir()
    _planned(tmp_path, jobs={"1": "j1"})
    issues = reading.run_detail(tmp_path, "r1")["issues"]
    assert [i["number"] for i in issues] == [1, 2] and issues[0]["job"] == "j1"


def test_건너뛴_이슈가_이유와_보인다(tmp_path):
    _planned(tmp_path)
    _event(tmp_path, "r1", "job_skipped", 2, "앞 이슈 #1 이 완료되지 않았다")
    row = reading.run_detail(tmp_path, "r1")["issues"][1]
    assert row["state"] == "skipped" and row["status"] == "skipped" and "앞 이슈 #1" in row["reason"]


def test_통합_진행이_보인다(tmp_path):
    _planned(tmp_path, integration={"branch": "auto/r1", "merged": [1], "merging": None, "pr": None})
    found = reading.run_detail(tmp_path, "r1")["integration"]
    assert found["branch"] == "auto/r1" and found["merged"] == [1] and found["total"] == 2


def test_합치는_중인_이슈는_합치기_단계로_보인다(tmp_path):
    (tmp_path / "j1").mkdir()
    _planned(tmp_path, jobs={"1": "j1"}, integration={"branch": "auto/r1", "merged": [], "merging": 1, "pr": None})
    row = reading.run_detail(tmp_path, "r1")["issues"][0]
    assert row["state"] == "running" and row["current"]["step"] == "integrate" and "합쳐" in row["now"]
    assert row["integrating"] is True


def test_옛_실행_기록도_읽는다(tmp_path):
    (tmp_path / "j1").mkdir()
    _run(tmp_path, jobs={"1": "j1"})
    detail = reading.run_detail(tmp_path, "r1")
    assert detail["integration"] is None and detail["issues"][0]["integrating"] is False


def test_합치기_단계가_막대에_있다(tmp_path):
    (tmp_path / "j1").mkdir()
    _lines(tmp_path / "j1" / "progress.jsonl", [{"at": "2026-11-07T10:00:00", "step": "integrate", "attempt": 1, "ok": True}])
    assert "integrate" in reading.job_detail(tmp_path, "j1")["done_steps"]


def test_이어_간_실행의_전체_수에_앞서_합친_이슈를_더한다(tmp_path):
    # 11/07 실제 시험: 끊겼다 이어 간 실행이 7개 중 1개를 합쳤는데 1 / 6 으로 보였다
    _planned(tmp_path, plan=[{"number": 2, "title": "둘", "after": [1]}], integration={"branch": "auto/r1", "merged": [1], "merging": None, "pr": None})
    assert reading.run_detail(tmp_path, "r1")["integration"]["total"] == 2



def _rows(*steps):
    """(단계, 시도, ok) 를 진행 기록 줄로"""
    return [{"at": f"2026-11-09T08:{i:02d}:00", "step": s, "attempt": a, "ok": ok, "note": ""} for i, (s, a, ok) in enumerate(steps)]


def test_막대는_지금_시도의_단계만_칠한다(tmp_path):
    """11/09 실시험 3 #111: 시도 4 인데 시도 2 에서 지난 QA 가 칠해져 있고 지금 하는 화면 대조는 비어 있었다."""
    _lines(tmp_path / "j" / "progress.jsonl", _rows(("design", 0, True), ("acceptance", 0, True), ("implement", 1, True), ("test", 1, True),
                                                    ("review", 1, True), ("look", 1, True), ("qa", 1, True), ("integrate", 1, False),
                                                    ("implement", 2, True), ("test", 2, True), ("review", 2, True)))
    assert reading.job_detail(tmp_path, "j")["done_steps"] == ["design", "acceptance", "implement", "test", "review"]
    _lines(tmp_path / "k" / "progress.jsonl", _rows(("design", 0, True), ("acceptance", 0, True), ("implement", 1, True), ("test", 1, True),
                                                    ("review", 1, True), ("look", 1, True)))
    assert reading.job_detail(tmp_path, "k")["done_steps"][-1] == "look"     # 화면 대조도 칸이 칠해진다


@pytest.mark.parametrize("last,step,word", [
    (("review", 2, True), "look", "화면"),
    (("implement", 2, True), "test", "프로젝트 시험"),
    (("look", 2, True), "qa", "인수 시험"),
    (("look", 2, False), "implement", "고치러"),
])
def test_모델_호출이_없는_단계도_지금_단계로_보인다(tmp_path, last, step, word):
    """11/09 실시험 3 #111: 화면을 찍는 30초 동안(모델 호출 없음) 지금 단계 글이 비어 있었다."""
    _lines(tmp_path / "j" / "progress.jsonl", _rows(("design", 0, True), ("acceptance", 0, True), last))
    _lines(tmp_path / "j" / "spans.jsonl", [_span("review", "start"), _span("review", "end")])
    got = reading.job_detail(tmp_path, "j")
    assert got["current"]["step"] == step and word in got["now"]


def test_보고까지_끝난_작업은_지금_단계가_없다(tmp_path):
    _submit(tmp_path, "j")
    assert reading.job_detail(tmp_path, "j")["current"] is None


# ---------- 끝난 작업 요약 기억(11/11: 요약 읽기가 지난 작업 1,620개를 매번 다시 읽어 3초 걸렸다) ----------

def _count_rows(monkeypatch):
    seen = []
    real = reading._rows

    def counting(path):
        seen.append(path.name)
        return real(path)

    monkeypatch.setattr(reading, "_rows", counting)
    return seen


def test_끝난_작업_요약은_기록이_그대로면_다시_읽지_않는다(tmp_path, monkeypatch):
    _submit(tmp_path, "job-2")
    first = reading._job_summary(tmp_path / "job-2")
    seen = _count_rows(monkeypatch)
    again = reading._job_summary(tmp_path / "job-2")
    assert again == first
    assert seen == [], "기록이 그대로인데 파일을 다시 읽었다"


def test_끝난_작업도_기록이_바뀌면_다시_읽는다(tmp_path):
    _submit(tmp_path, "job-3", status="gave_up")
    assert reading._job_summary(tmp_path / "job-3")["state"] == "waiting"
    with (tmp_path / "job-3" / "progress.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"at": "2026-11-06T12:00:00", "step": "decision", "attempt": 1, "ok": None, "note": "approve"}) + "\n")
    assert reading._job_summary(tmp_path / "job-3")["state"] != "waiting", "사람이 결정한 뒤에도 확인 대기로 남았다"


def test_도는_작업은_매번_새로_읽는다(tmp_path, monkeypatch):
    _lines(tmp_path / "job-5" / "progress.jsonl", [{"at": "2026-11-06T10:00:00", "step": "design", "attempt": 0, "ok": True, "note": ""}])
    _lines(tmp_path / "job-5" / "spans.jsonl", [_span("implement", "start")])
    assert reading._job_summary(tmp_path / "job-5")["current"] is not None
    seen = _count_rows(monkeypatch)
    reading._job_summary(tmp_path / "job-5")
    assert "progress.jsonl" in seen
