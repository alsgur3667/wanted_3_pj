"""실행 보고서와 숫자: 손으로 만든 기록 폴더로 값을 정확히 본다."""

from __future__ import annotations

import json

import pytest

from agent_host.jobs.__main__ import main
from agent_host.jobs.report import build_metrics, render_report, write_report


def _lines(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def _call(step, role, model, sec, turns, **tokens):
    return {"at": "t", "call": 1, "step": step, "role": role, "requested": model, "actual": f"claude-{model}", "ok": True, "turns": turns, "sec": sec,
            "denied": 0, "error": "", "input_tokens": tokens.get("i", 0), "output_tokens": tokens.get("o", 0),
            "cache_read_tokens": tokens.get("cr", 0), "cache_write_tokens": tokens.get("cw", 0)}


@pytest.fixture
def home(tmp_path):
    run = tmp_path / "runs" / "r1"
    run.mkdir(parents=True)
    (run / "run.json").write_text(json.dumps({
        "id": "r1", "repo": "me/repo", "status": "done", "started_at": "2026-11-06T10:00:00", "ended_at": "2026-11-06T10:30:00",
        "start_commit": "aaa", "runner_commit": "bbb", "models": {"worker": "sonnet"}, "jobs": {"1": "job-1", "2": "job-2"}}), encoding="utf-8")
    _lines(run / "events.jsonl", [{"at": "t", "kind": "limit_wait", "issue": 2, "note": "1"}])
    j1, j2 = tmp_path / "job-1", tmp_path / "job-2"
    _lines(j1 / "calls.jsonl", [_call("design", "designer", "opus", 10, 2, i=100, o=10, cr=5, cw=1), _call("implement", "worker", "sonnet", 20, 3, i=200, o=20)])
    _lines(j1 / "progress.jsonl", [
        {"at": "2026-11-06T10:00:00", "step": "prepare", "attempt": 0, "ok": None, "note": ""},
        {"at": "2026-11-06T10:05:00", "step": "implement", "attempt": 1, "ok": True, "note": ""},
        {"at": "2026-11-06T10:06:00", "step": "submit", "attempt": 1, "ok": None, "note": "done"}])
    _lines(j2 / "calls.jsonl", [_call("implement", "worker", "sonnet", 40, 5, i=300, o=30)])
    _lines(j2 / "progress.jsonl", [
        {"at": "2026-11-06T10:10:00", "step": "implement", "attempt": 1, "ok": True, "note": ""},
        {"at": "2026-11-06T10:11:00", "step": "implement", "attempt": 3, "ok": True, "note": ""},
        {"at": "2026-11-06T10:20:00", "step": "submit", "attempt": 3, "ok": None, "note": "gave_up"}])
    _lines(j2 / "problems.jsonl", [
        {"at": "t", "kind": "qa_unknown", "step": "qa", "attempt": 1, "summary": "QA 실패: test_a", "call": None, "handled": ""},
        {"at": "t", "kind": "qa_unknown", "step": "qa", "attempt": 3, "summary": "QA 실패: test_a", "call": None, "handled": ""},
        {"at": "t", "kind": "review_fix", "step": "review", "attempt": 2, "summary": "지적", "call": None, "handled": ""}])
    return tmp_path


def test_숫자를_정확히_센다(home):
    m = build_metrics(home / "runs" / "r1", home)
    assert m["sec"] == 1800 and m["first_try"] == 1 and m["counts"] == {"done": 1, "gave_up": 1}
    a, b = m["issues"]
    assert a["number"] == 1 and a["status"] == "done" and a["attempts"] == 1 and a["calls"] == 2 and a["turns"] == 5 and a["sec"] == 360 and a["problems"] == 0
    assert a["tokens"] == {"input": 300, "output": 30, "cache_read": 5, "cache_write": 1}
    assert b["status"] == "gave_up" and b["attempts"] == 3 and b["problems"] == 3 and b["sec"] == 600
    assert m["problems"] == {"qa_unknown": 2, "review_fix": 1}
    worker = m["roles"]["implement · sonnet"]
    assert worker == {"calls": 2, "sec": 60, "avg_sec": 30, "tokens": 550}
    assert m["limit_waits"] == 1 and m["missing"] == 0


def test_보고서에_결론과_이슈와_문제와_성능과_조건이_있다(home):
    text = render_report(json.loads((home / "runs" / "r1" / "run.json").read_text(encoding="utf-8")), build_metrics(home / "runs" / "r1", home), home)
    for word in ("## 결론", "## 이슈별 결과", "## 문제와 원인", "## 성능", "## 실행 조건", "완료 1", "포기 1", "`aaa`", "`bbb`", "QA 실패: test_a"):
        assert word in text, word
    assert "총괄" not in text and "기록 일부 없음" not in text


def test_요청과_계획이_있으면_넣는다(home):
    (home / "runs" / "r1" / "brief.json").write_text(json.dumps({"목표": "우주를 만든다"}, ensure_ascii=False), encoding="utf-8")
    (home / "runs" / "r1" / "plan.json").write_text(json.dumps({"understood": "이해한 내용", "next": ["#21 을 넣는다"]}, ensure_ascii=False), encoding="utf-8")
    text = render_report(json.loads((home / "runs" / "r1" / "run.json").read_text(encoding="utf-8")), build_metrics(home / "runs" / "r1", home), home)
    assert "우주를 만든다" in text and "이해한 내용" in text and "#21 을 넣는다" in text


def test_토큰이_없는_옛_작업은_기록_없음이다(home):
    _lines(home / "job-1" / "calls.jsonl", [{"at": "t", "step": "design", "role": "designer", "requested": "opus", "actual": "x", "ok": True, "turns": 1, "sec": 1, "denied": 0, "error": ""}])
    m = build_metrics(home / "runs" / "r1", home)
    assert m["issues"][0]["tokens"] is None
    assert "기록 없음" in render_report({"id": "r1", "jobs": {}}, m, home)


def test_깨진_줄이나_없는_작업이_있어도_보고서가_나오고_밝힌다(home):
    with (home / "job-1" / "calls.jsonl").open("a", encoding="utf-8") as f:
        f.write("{깨진 줄\n")
    (home / "runs" / "r1" / "run.json").write_text(json.dumps({
        "id": "r1", "status": "done", "jobs": {"1": "job-1", "3": "없는-작업"}}), encoding="utf-8")
    m = build_metrics(home / "runs" / "r1", home)
    assert m["missing"] == 2 and m["issues"][1]["status"] == "unknown"
    assert "기록 일부 없음" in render_report({"id": "r1", "jobs": {}}, m, home)


def test_파일을_쓰고_index_를_중복하지_않는다(home):
    write_report(home / "runs" / "r1", home)
    write_report(home / "runs" / "r1", home)
    run = home / "runs" / "r1"
    assert (run / "report.md").exists() and json.loads((run / "metrics.json").read_text(encoding="utf-8"))["first_try"] == 1
    rows = (home / "runs" / "index.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(rows) == 1 and json.loads(rows[0])["id"] == "r1" and json.loads(rows[0])["counts"] == {"done": 1, "gave_up": 1}


def test_html_은_글자를_이스케이프하고_외부_자원이_없다(home):
    _lines(home / "job-2" / "problems.jsonl", [{"at": "t", "kind": "cli_error", "step": "implement", "attempt": 1, "summary": "<script>나쁨</script>", "call": 1, "handled": ""}])
    write_report(home / "runs" / "r1", home)
    html = (home / "runs" / "r1" / "report.html").read_text(encoding="utf-8")
    assert "<script>" not in html and "&lt;script&gt;" in html and "http" not in html and "<table>" in html


def test_문제_요약의_줄바꿈이_목록을_깨지_않는다(home):
    _lines(home / "job-2" / "problems.jsonl", [{"at": "t", "kind": "cli_error", "step": "implement", "attempt": 1, "summary": "한 줄\n## 둘째 줄", "call": 1, "handled": ""}])
    text = render_report(json.loads((home / "runs" / "r1" / "run.json").read_text(encoding="utf-8")), build_metrics(home / "runs" / "r1", home), home)
    assert "한 줄 ## 둘째 줄" in text and "\n## 둘째" not in text


def test_표_칸의_세로줄이_표를_깨지_않는다(home):
    run = json.loads((home / "runs" / "r1" / "run.json").read_text(encoding="utf-8"))
    metrics = build_metrics(home / "runs" / "r1", home)
    metrics["issues"][0]["job"] = "a|b"
    assert "a\\|b" in render_report(run, metrics, home)


def test_쓰기가_실패해도_예외를_내지_않는다(home):
    (home / "runs" / "r1" / "report.md").mkdir()
    assert write_report(home / "runs" / "r1", home) is False


def test_명령으로_다시_만든다(home, monkeypatch, capsys):
    monkeypatch.setenv("AGENT_JOBS_DIR", str(home))
    assert main(["report", "r1"]) == 0
    assert (home / "runs" / "r1" / "report.html").exists() and "report.md" in capsys.readouterr().out


def test_없는_실행은_알린다(home, monkeypatch, capsys):
    monkeypatch.setenv("AGENT_JOBS_DIR", str(home))
    assert main(["report", "없음"]) == 2
    assert "없음" in capsys.readouterr().out


def test_프롬프트_버전과_큰_조각과_비용을_센다(home):
    rows = [{**_call("implement", "worker", "sonnet", 20, 3, i=10, o=1), "prompt_template": "implement", "prompt_version": "abc", "prompt_chars": 100,
             "prompt_parts": [{"part": "diff", "kind": "data", "chars": 90, "sha256": "x", "cut_from": 500}], "cost_usd": 0.25},
            {**_call("implement", "worker", "sonnet", 40, 3, i=30, o=1), "prompt_template": "implement", "prompt_version": "abc", "prompt_chars": 300,
             "prompt_parts": [{"part": "plan", "kind": "data", "chars": 250, "sha256": "x"}], "cost_usd": 0.25}]
    _lines(home / "job-1" / "calls.jsonl", rows)
    m = build_metrics(home / "runs" / "r1", home)
    v = m["prompts"]["implement@abc"]
    assert v == {"calls": 2, "avg_chars": 200, "tokens": 42, "avg_sec": 30}
    assert m["largest_parts"][0]["part"] == "plan" and m["largest_parts"][0]["chars"] == 250
    assert m["cut_parts"] == 1 and m["cost_usd"] == 0.5
    text = render_report(json.loads((home / "runs" / "r1" / "run.json").read_text(encoding="utf-8")), m, home)
    assert "implement@abc" in text and "청구액이 아니" in text and "잘린 자료 1건" in text


def test_판정이_붙은_QA_실패를_두_번_세지_않는다(home):
    _lines(home / "job-2" / "problems.jsonl", [
        {"at": "t", "kind": "qa_unknown", "step": "qa", "attempt": 1, "summary": "a", "call": None, "handled": ""},
        {"at": "t", "kind": "qa_code", "step": "arbitrate", "attempt": 1, "summary": "b", "call": None, "handled": ""},
        {"at": "t", "kind": "qa_unknown", "step": "qa", "attempt": 2, "summary": "c", "call": None, "handled": ""}])
    m = build_metrics(home / "runs" / "r1", home)
    assert m["problems"] == {"qa_code": 1, "qa_unknown": 1} and m["issues"][1]["problems"] == 2


def test_이상한_계획_파일이_있어도_보고서_쓰기는_예외를_내지_않는다(home):
    (home / "runs" / "r1" / "plan.json").write_text("[1]", encoding="utf-8")
    assert write_report(home / "runs" / "r1", home) in (True, False)


def test_다른_실행의_호출과_시간은_세지_않는다(home):
    earlier = {**_call("implement", "worker", "sonnet", 500, 50, i=9000, o=900), "run_id": "r0"}
    mine = {**_call("implement", "worker", "sonnet", 60, 6, i=600, o=60), "run_id": "r1"}
    _lines(home / "job-2" / "calls.jsonl", [earlier, mine])
    _lines(home / "job-2" / "progress.jsonl", [
        {"at": "2026-11-06T08:00:00", "step": "implement", "attempt": 1, "ok": True, "note": "", "run_id": "r0"},
        {"at": "2026-11-06T10:10:00", "step": "implement", "attempt": 2, "ok": True, "note": "", "run_id": "r1"},
        {"at": "2026-11-06T10:12:00", "step": "submit", "attempt": 2, "ok": None, "note": "done", "run_id": "r1"}])
    m = build_metrics(home / "runs" / "r1", home)
    row = m["issues"][1]
    assert row["calls"] == 1 and row["turns"] == 6 and row["sec"] == 120 and row["tokens"]["input"] == 600 and row["attempts"] == 2


def test_아침_결정_시간은_작업_시간에_넣지_않는다(home):
    _lines(home / "job-2" / "progress.jsonl", [
        {"at": "2026-11-06T10:10:00", "step": "implement", "attempt": 1, "ok": True, "note": ""},
        {"at": "2026-11-06T10:12:00", "step": "submit", "attempt": 1, "ok": None, "note": "done"},
        {"at": "2026-11-07T09:00:00", "step": "decision", "attempt": 1, "ok": None, "note": "approve"}])
    assert build_metrics(home / "runs" / "r1", home)["issues"][1]["sec"] == 120


def test_기록_실패_수를_기록_일부_없음에_넣는다(home):
    path = home / "runs" / "r1" / "run.json"
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "failures": 2}), encoding="utf-8")
    m = build_metrics(home / "runs" / "r1", home)
    assert m["missing"] == 2 and "기록 일부 없음" in render_report(json.loads(path.read_text(encoding="utf-8")), m, home)


def test_보고서에_합친_이슈와_비교_링크와_건너뜀이_있다(home):
    run_dir = home / "runs" / "r1"
    data = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    data["repo"] = "o/r"
    data["plan"] = [{"number": 7, "title": "일곱", "after": []}, {"number": 8, "title": "여덟", "after": [7]}]
    data["integration"] = {"branch": "auto/r1", "merged": [7], "rows": [{"number": 7, "job": "x", "sha": "abc1234"}], "pr": "https://example.invalid/pull/3",
                           "final_failed": ["이슈 #7 의 인수 시험 실패: test_a"], "review": "도움말 표에 키가 없다", "main_conflict": True}
    (run_dir / "run.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    with (run_dir / "events.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"at": "2026-11-07T10:00:00", "kind": "job_skipped", "issue": 8, "note": "앞 이슈 #7 이 완료되지 않았다"}, ensure_ascii=False) + "\n")
    text = render_report(data, build_metrics(run_dir, home), home)
    assert "`auto/r1`" in text and "https://example.invalid/pull/3" in text
    assert "https://github.com/o/r/compare/abc1234%5E...abc1234" in text
    assert "#8" in text and "앞 이슈 #7" in text and "test_a" in text and "도움말 표" in text and "main" in text


def test_옛_실행_보고서에는_통합_절이_없다(home):
    run_dir = home / "runs" / "r1"
    data = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    assert "## 통합 브랜치" not in render_report(data, build_metrics(run_dir, home), home)

