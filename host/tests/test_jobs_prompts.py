"""보낸 프롬프트 기록: 글을 조각으로 쌓고, 틀이 바뀔 때만 버전이 바뀐다."""

from __future__ import annotations

import hashlib

from agent_host.jobs.prompts import Prompt
from agent_host.jobs.records import JobRecords, Masker


def _p(fixed="규칙", issue="본문", mark="m1"):
    return Prompt("implement", marks=(mark,)).fixed(f"앞 <x-{mark}>").data("issue", issue).fixed(f"</x-{mark}> {fixed}")


def test_글은_넣은_순서대로_이어진다():
    assert _p().text == "앞 <x-m1>본문</x-m1> 규칙"


def test_자료가_바뀌어도_버전은_같고_틀이_바뀌면_달라진다():
    assert _p(issue="다른 본문").version == _p().version
    assert _p(fixed="새 규칙").version != _p().version
    assert len(_p().version) == 12


def test_경계_표시가_달라도_버전은_같다():
    assert _p(mark="abc").version == _p(mark="xyz").version


def test_조건부_글은_보내지_않아도_버전에_들어간다():
    def make(on):
        return Prompt("x").fixed("앞").fixed("지적:", when=on).data("feedback", "내용", when=on)
    assert make(True).version == make(False).version
    assert make(True).text == "앞지적:내용" and make(False).text == "앞"
    assert [x["part"] for x in make(False).parts] == ["fixed"]
    changed = Prompt("x").fixed("앞").fixed("바뀐 지적:", when=False).data("feedback", "내용", when=False)
    assert changed.version != make(False).version


def test_조각마다_크기와_해시를_남긴다():
    parts = _p().parts
    assert [(x["part"], x["kind"]) for x in parts] == [("fixed", "fixed"), ("issue", "data"), ("fixed", "fixed")]
    assert parts[1]["chars"] == 2 and parts[1]["sha256"] == hashlib.sha256("본문".encode()).hexdigest()


def test_잘린_자료는_원래_크기를_남긴다():
    p = Prompt("review").data("diff", "가" * 10, cut_from=500)
    assert p.parts[0]["chars"] == 10 and p.parts[0]["cut_from"] == 500


def test_전체_해시와_글자_수():
    p = _p()
    assert p.sha256 == hashlib.sha256(p.text.encode()).hexdigest() and p.chars == len(p.text)


def test_뒤에_고정_글을_더해도_같은_객체로_쓴다():
    p = Prompt("design").fixed("앞")
    version = p.version
    assert p.fixed("뒤").text == "앞뒤" and p.version != version


def test_본문을_파일에_쓰고_가린다(tmp_path):
    rec = JobRecords(tmp_path / "job", tmp_path / "private", Masker(["secret-home"]))
    assert rec.save_prompt(3, Prompt("x").data("a", "secret-home 경로")) is True
    text = (tmp_path / "job" / "prompts" / "3.txt").read_text(encoding="utf-8")
    assert "secret-home" not in text and "경로" in text


def test_비공개_프롬프트는_끝난_뒤에_옮긴다(tmp_path):
    rec = JobRecords(tmp_path / "job", tmp_path / "private", Masker([]))
    rec.save_prompt(2, Prompt("x").data("a", "시험 코드"), private=True)
    assert not (tmp_path / "job" / "prompts").exists()
    rec.publish_private()
    assert (tmp_path / "job" / "prompts" / "2.txt").read_text(encoding="utf-8") == "시험 코드"


def test_저장을_끄면_본문을_쓰지_않는다(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENT_JOBS_SAVE_PROMPTS", "0")
    rec = JobRecords(tmp_path / "job", tmp_path / "private", Masker([]))
    assert rec.save_prompt(1, Prompt("x").data("a", "본문")) is False
    assert not (tmp_path / "job" / "prompts").exists()


def test_저장에_실패해도_예외를_내지_않는다(tmp_path):
    blocked = tmp_path / "job"
    blocked.write_text("막음", encoding="utf-8")
    rec = JobRecords(blocked, tmp_path / "private", Masker([]))
    assert rec.save_prompt(1, Prompt("x").data("a", "본문")) is False and rec.failures == 1
