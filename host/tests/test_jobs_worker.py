"""밤샘 작업의 CLI 작업자. 실제 CLI 대신 대본대로 답하는 가짜 실행 파일로 시험한다."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from agent_host.jobs.cli_worker import CliWorker, LimitReached

FAKE = Path(__file__).with_name("fake_claude.py")
INIT = {"type": "system", "subtype": "init", "tools": ["Read"], "mcp_servers": []}


def done(text="끝", **kw):
    return {"type": "result", "subtype": "success", "is_error": False, "result": text, "num_turns": 4,
            "permission_denials": [], **kw}


class Rig:
    def __init__(self, tmp: Path):
        self.tmp, self.record = tmp, tmp / "record.jsonl"
        (tmp / "work").mkdir()

    def make(self, runs, settings=None):
        plan = self.tmp / "plan.json"
        plan.write_text(json.dumps({"runs": runs, "record": str(self.record)}, ensure_ascii=False), encoding="utf-8")
        env = {**os.environ, "FAKE_CLAUDE_PLAN": str(plan), "ANTHROPIC_API_KEY": "sk-x", "GITHUB_TOKEN": "ghp-x",
               "NOTION_TOKEN": "n-x", "LLM_GPT_API_KEY": "k"}
        return CliWorker([sys.executable, str(FAKE)], env=env, settings=settings or {"permissions": {"deny": ["Bash(git push*)"]}},
                         extra_env=("FAKE_CLAUDE_PLAN",))

    def call(self, n=0):
        return json.loads(self.record.read_text(encoding="utf-8").splitlines()[n])


@pytest.fixture
def rig(tmp_path):
    return Rig(tmp_path)


def _value(argv, flag):
    return argv[argv.index(flag) + 1]


def test_작업자는_권한_검사를_켜고_정한_옵션으로_실행한다(rig):
    rig.make([{"events": [INIT, done()]}]).run("고쳐라", rig.tmp / "work", "haiku", "worker", max_turns=20)
    call = rig.call()
    argv = call["argv"]
    assert argv[0] == "-p" and _value(argv, "--permission-mode") == "auto" and _value(argv, "--permission-prompts") == "none"
    assert _value(argv, "--setting-sources") == "" and "--strict-mcp-config" in argv and "--no-session-persistence" in argv
    assert _value(argv, "--model") == "haiku" and _value(argv, "--max-turns") == "20"
    assert json.loads(_value(argv, "--settings")) == {"permissions": {"deny": ["Bash(git push*)"]}}
    assert "--tools" not in argv and "bypassPermissions" not in argv and "--dangerously-skip-permissions" not in argv
    assert Path(call["cwd"]).name == "work" and call["stdin"] == "고쳐라"


def test_설계자는_읽기_도구만_쓴다(rig):
    rig.make([{"events": [INIT, done()]}]).run("계획", rig.tmp / "work", "haiku", "designer", max_turns=20)
    assert _value(rig.call()["argv"], "--tools") == "Read,Grep,Glob"


def test_판정자는_도구가_없다(rig):
    rig.make([{"events": [{**INIT, "tools": []}, done()]}]).run("판정", rig.tmp / "work", "haiku", "judge", max_turns=2)
    assert _value(rig.call()["argv"], "--tools") == ""


def test_리뷰어는_읽기_도구만_쓴다(rig):
    rig.make([{"events": [INIT, done()]}]).run("리뷰", rig.tmp / "work", "haiku", "reviewer", max_turns=12)
    assert _value(rig.call()["argv"], "--tools") == "Read,Grep,Glob"


def test_리뷰어가_쓰기_도구를_쓰면_실패로_돌려준다(rig):
    use = {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Edit", "input": {}}]}}
    r = rig.make([{"events": [INIT, use, done()]}]).run("x", rig.tmp / "work", "haiku", "reviewer", max_turns=2)
    assert r.ok is False and "Edit" in r.error


def test_실제로_답한_모델을_돌려준다(rig):
    said = {"type": "assistant", "message": {"model": "claude-haiku-x", "content": [{"type": "text", "text": "끝"}]}}
    r = rig.make([{"events": [INIT, said, done()]}]).run("x", rig.tmp / "work", "haiku", "judge", max_turns=2)
    assert r.model == "claude-haiku-x"


def test_모르는_역할은_거절한다(rig):
    with pytest.raises(ValueError):
        rig.make([{}]).run("x", rig.tmp / "work", "haiku", "admin", max_turns=1)


def test_허용_목록_환경만_넘긴다(rig):
    rig.make([{"events": [INIT, done()]}]).run("x", rig.tmp / "work", "haiku", "worker", max_turns=1)
    names = {n.upper() for n in rig.call()["env"]}
    assert "PATH" in names and "SYSTEMROOT" in names
    assert not {"ANTHROPIC_API_KEY", "GITHUB_TOKEN", "NOTION_TOKEN", "LLM_GPT_API_KEY", "CLAUDECODE"} & names


def test_결과에_글_도구_턴_시간을_담는다(rig):
    use = {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Edit", "input": {"file_path": "a.py"}}]}}
    r = rig.make([{"events": [INIT, use, done("고쳤다")]}]).run("x", rig.tmp / "work", "haiku", "worker", max_turns=9)
    assert r.ok is True and r.text == "고쳤다" and r.turns == 4 and r.sec >= 0
    assert r.tools[0].startswith("Edit") and "a.py" in r.tools[0]


def test_차단된_동작을_결과에_남긴다(rig):
    denial = {"tool_name": "Bash", "tool_input": {"command": "git push origin main"}}
    r = rig.make([{"events": [INIT, done(permission_denials=[denial])]}]).run("x", rig.tmp / "work", "haiku", "worker", max_turns=9)
    assert r.ok is True and "git push origin main" in r.denied[0]


def test_판정자가_도구를_쓰면_실패로_돌려준다(rig):
    use = {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {}}]}}
    r = rig.make([{"events": [{**INIT, "tools": []}, use, done()]}]).run("x", rig.tmp / "work", "haiku", "judge", max_turns=2)
    assert r.ok is False and "Bash" in r.error


def test_설계자가_쓰기_도구를_쓰면_실패로_돌려준다(rig):
    use = {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Edit", "input": {}}]}}
    r = rig.make([{"events": [INIT, use, done()]}]).run("x", rig.tmp / "work", "haiku", "designer", max_turns=2)
    assert r.ok is False and "Edit" in r.error


def test_한도에_닿으면_풀리는_시각과_함께_알린다(rig):
    limit = {"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "resetsAt": 1793858400}}
    fail = {"type": "result", "subtype": "error", "is_error": True, "result": "limit"}
    with pytest.raises(LimitReached) as e:
        rig.make([{"events": [INIT, limit, fail]}]).run("x", rig.tmp / "work", "haiku", "worker", max_turns=9)
    assert e.value.reset_at == 1793858400


def test_턴_상한에_닿으면_실패로_돌려준다(rig):
    stop = {"type": "result", "subtype": "error_max_turns", "is_error": True, "result": "", "num_turns": 9}
    r = rig.make([{"events": [INIT, stop]}]).run("x", rig.tmp / "work", "haiku", "worker", max_turns=9)
    assert r.ok is False and "턴" in r.error and r.turns == 9


def test_다른_오류는_실패로_돌려준다(rig):
    r = rig.make([{"events": [INIT], "exit": 3, "stderr": "boom"}]).run("x", rig.tmp / "work", "haiku", "worker", max_turns=9)
    assert r.ok is False and "3" in r.error and "boom" in r.error


def test_JSON이_아닌_줄과_객체가_아닌_줄은_건너뛴다(rig):
    r = rig.make([{"events": ["안내 문구", "123", "null", INIT, done("답")]}]).run("x", rig.tmp / "work", "haiku", "worker", max_turns=9)
    assert r.ok is True and r.text == "답"


def test_시간_초과면_프로세스_나무를_끝낸다(rig):
    t0 = time.monotonic()
    r = rig.make([{"events": [INIT], "hang": True}]).run("x", rig.tmp / "work", "haiku", "worker", max_turns=9, timeout=3)
    assert r.ok is False and "초" in r.error and time.monotonic() - t0 < 30
    pid = rig.call()["pid"]
    out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True, errors="replace").stdout
    assert str(pid) not in out


def test_실행_파일이_없으면_실패로_돌려준다(rig, tmp_path):
    worker = CliWorker([str(tmp_path / "없음.exe")], env=dict(os.environ), settings={})
    r = worker.run("x", rig.tmp / "work", "haiku", "worker", max_turns=1)
    assert r.ok is False and "설치" in r.error
