"""자동화 작업 기록: 가리기, 실패해도 멈추지 않기, 비공개 원문."""

from __future__ import annotations

import json

from agent_host.jobs.records import JobRecords, Masker, classify_step, default_masker


def _rows(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]


def test_기록은_쓰기_전에_가린다(tmp_path):
    rec = JobRecords(tmp_path / "job", tmp_path / "private", Masker(["C:\\Users\\me"]))
    rec.add_problem("cli_error", "implement", 1, r"C:\Users\me\x 실패 ghp_" + "a" * 30)
    text = (tmp_path / "job" / "problems.jsonl").read_text(encoding="utf-8")
    assert "Users" not in text and "ghp_" not in text


def test_JSON_으로_겹친_역슬래시와_대소문자가_달라도_가린다():
    m = Masker(["C:\\Users\\me"])
    assert "Users" not in m.clean(json.dumps({"p": "c:\\users\\ME\\a"}))


def test_기본_가리기는_홈과_사용자_이름을_넣고_짧은_값은_뺀다(tmp_path):
    m = default_masker(home=tmp_path / "hong", env={"USERNAME": "hong", "USER": "ab"})
    assert "hong" not in m.clean(f"{tmp_path}/hong 그리고 hong")
    assert "ab" in m.clean("about")


def test_문제_한_줄의_형식(tmp_path):
    rec = JobRecords(tmp_path / "job", tmp_path / "private", Masker([]))
    rec.add_problem("review_fix", "review", 2, "지적", call=5, handled="retry")
    row = _rows(tmp_path / "job" / "problems.jsonl")[0]
    assert {k: row[k] for k in ("kind", "step", "attempt", "summary", "call", "handled")} == {
        "kind": "review_fix", "step": "review", "attempt": 2, "summary": "지적", "call": 5, "handled": "retry"}
    assert row["at"]


def test_기록을_못_써도_예외를_내지_않고_센다(tmp_path):
    blocked = tmp_path / "job"
    blocked.write_text("파일이 폴더 자리를 막는다", encoding="utf-8")
    rec = JobRecords(blocked, tmp_path / "private", Masker([]))
    rec.add_problem("crash", "qa", 1, "x")
    rec.tool({"tool": "Read"})
    rec.transcript_writer(1)("x\n")
    assert rec.failures == 3


def test_비공개_원문은_끝난_뒤에야_작업_폴더로_옮긴다(tmp_path):
    rec = JobRecords(tmp_path / "job", tmp_path / "private", Masker([]))
    rec.transcript_writer(3, private=True)('{"secret":"test code"}\n')
    assert not list((tmp_path / "job").rglob("3.jsonl"))
    rec.publish_private()
    assert "test code" in (tmp_path / "job" / "transcript" / "3.jsonl").read_text(encoding="utf-8")
    assert not (tmp_path / "private" / "transcript").exists()


def test_비공개_도구_기록도_끝난_뒤에_합친다(tmp_path):
    rec = JobRecords(tmp_path / "job", tmp_path / "private", Masker([]))
    rec.tool({"tool": "Read", "target": "공개"})
    rec.tool({"tool": "Read", "target": "비공개"}, private=True)
    assert [r["target"] for r in _rows(tmp_path / "job" / "tools.jsonl")] == ["공개"]
    rec.publish_private()
    assert sorted(r["target"] for r in _rows(tmp_path / "job" / "tools.jsonl")) == ["공개", "비공개"]
    assert not (tmp_path / "private" / "tools.jsonl").exists()


def test_재시작해_같은_번호로_옮겨도_원문을_덮어쓰지_않는다(tmp_path):
    rec = JobRecords(tmp_path / "job", tmp_path / "private", Masker([]))
    rec.transcript_writer(2)("앞\n")
    rec.transcript_writer(2, private=True)("뒤\n")
    rec.publish_private()
    assert (tmp_path / "job" / "transcript" / "2.jsonl").read_text(encoding="utf-8") == "앞\n뒤\n"


def test_비공개_폴더가_없어도_옮기기는_조용히_끝난다(tmp_path):
    rec = JobRecords(tmp_path / "job", tmp_path / "private", Masker([]))
    rec.publish_private()
    assert rec.failures == 0


def test_원문은_호출당_상한을_넘으면_잘렸다고_적는다(tmp_path):
    rec = JobRecords(tmp_path / "job", tmp_path / "private", Masker([]), transcript_limit=50)
    w = rec.transcript_writer(1)
    for _ in range(10):
        w("x" * 20 + "\n")
    text = (tmp_path / "job" / "transcript" / "1.jsonl").read_text(encoding="utf-8")
    assert len(text) < 200 and text.count("잘림") == 1


def test_원문_줄도_가린다(tmp_path):
    rec = JobRecords(tmp_path / "job", tmp_path / "private", Masker(["hong-home"]))
    rec.transcript_writer(1)('{"path":"HONG-HOME/a"}\n')
    assert "hong" not in (tmp_path / "job" / "transcript" / "1.jsonl").read_text(encoding="utf-8").lower()


def test_단계와_판정을_문제_종류로_나눈다():
    assert classify_step("test", "x", False) == "test_fail"
    assert classify_step("review", "x", False) == "review_fix"
    assert classify_step("qa", "x", False) == "qa_unknown"
    assert classify_step("arbitrate", "시험을 다시 썼다: x", True) == "qa_test"
    assert classify_step("arbitrate", "시험이 틀렸다고 보았으나 다시 쓰지 못했다", False) == "qa_test"
    assert classify_step("arbitrate", "코드 쪽 문제: x", False) == "qa_code"
    assert classify_step("arbitrate", "판정을 알아볼 수 없어 그대로 둔다", False) is None
    assert classify_step("test", "x", True) is None
    assert classify_step("give_up", "x", False) is None
    assert classify_step("implement", "작업자가 끝내지 못했다", False) is None    # 호출 기록이 이미 남긴다
