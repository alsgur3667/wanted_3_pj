"""내 PC CLI 를 모델로 쓰는 CliLLM. 실제 CLI 대신 대본대로 답하는 가짜 실행 파일로 시험한다."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from agent_host.cli_llm import CliLLM
from agent_host.llm import LLMError, TurnEnd

FAKE = Path(__file__).with_name("fake_claude.py")
INIT = {"type": "system", "subtype": "init", "tools": [], "mcp_servers": []}
USER = [{"role": "system", "content": "지시"}, {"role": "user", "content": "안녕"}]
TOOL = {"type": "function", "function": {"name": "a__t", "description": "d", "parameters": {"type": "object"}}}


def delta(text):
    return {"type": "stream_event", "event": {"delta": {"type": "text_delta", "text": text}}}


def done(text="", **kw):
    return {"type": "result", "subtype": "success", "is_error": False, "result": text,
            "usage": {"input_tokens": 2, "cache_creation_input_tokens": 10, "cache_read_input_tokens": 3,
                      "output_tokens": 5}, **kw}


def failed(text="오류"):
    return {"type": "result", "subtype": "error", "is_error": True, "result": text}


class Rig:
    def __init__(self, tmp_path: Path):
        self.tmp = tmp_path
        self.record = tmp_path / "record.jsonl"

    def make(self, runs, auth=None, fake=FAKE, workdir=None, auth_raw=None, **kw) -> CliLLM:
        plan = {"runs": runs, "record": str(self.record)}
        if auth is not None:
            plan["auth"] = auth
        if auth_raw is not None:
            plan["auth_raw"] = auth_raw
        path = self.tmp / "plan.json"
        path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
        env = {**os.environ, "FAKE_CLAUDE_PLAN": str(path), "ANTHROPIC_API_KEY": "sk-x", "OPENAI_API_KEY": "sk-y",
               "CLAUDECODE": "1"}
        return CliLLM([sys.executable, str(fake)], workdir=workdir or self.tmp / "empty", env=env, **kw)

    def calls(self):
        return [json.loads(line) for line in self.record.read_text(encoding="utf-8").splitlines()]


@pytest.fixture
def rig(tmp_path):
    return Rig(tmp_path)


@pytest.fixture(autouse=True)
def _fixed_nonce(monkeypatch):
    monkeypatch.setattr("agent_host.cli_llm.new_nonce", lambda: "N0")


async def _drain(llm, messages=USER, tools=(), meta=None):
    return [p async for p in llm.stream(messages, list(tools), meta=meta)]


def _text(parts):
    return "".join(p for p in parts if isinstance(p, str))


def _alive(pid: int) -> bool:
    out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True, errors="replace").stdout
    return str(pid) in out


def _gone(pid: int, wait: float = 5) -> bool:
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if not _alive(pid):
            return True
        time.sleep(0.1)
    return False


def _value(argv, flag):
    return argv[argv.index(flag) + 1]


@pytest.mark.anyio
async def test_글을_흘리고_TurnEnd에_사용량을_넣는다(rig):
    parts = await _drain(rig.make([{"events": [INIT, delta("안"), delta("녕"), done("안녕")]}]))
    assert [p for p in parts if isinstance(p, str)] == ["안", "녕"]
    assert parts[-1] == TurnEnd("안녕", [], {"prompt_tokens": 15, "completion_tokens": 5})


@pytest.mark.anyio
async def test_고정_인자와_환경으로_실행한다(rig):
    await _drain(rig.make([{"events": [INIT, done("x")]}]))
    call = rig.calls()[0]
    argv = call["argv"]
    assert argv[0] == "-p" and _value(argv, "--output-format") == "stream-json"
    assert "--verbose" in argv and "--include-partial-messages" in argv
    assert _value(argv, "--tools") == "" and _value(argv, "--setting-sources") == ""
    assert "--strict-mcp-config" in argv and "--no-session-persistence" in argv
    assert _value(argv, "--model") == "sonnet"
    assert not {"ANTHROPIC_API_KEY", "OPENAI_API_KEY", "CLAUDECODE"} & set(call["env"])
    assert Path(call["cwd"]).name == "empty"
    assert call["system"].startswith("지시") and 'role="user"' in call["stdin"] and "안녕" in call["stdin"]


@pytest.mark.anyio
async def test_지시문_임시_파일을_남기지_않는다(rig):
    llm = rig.make([{"events": [INIT, done("x")]}])
    await _drain(llm)
    assert list((rig.tmp / "empty").iterdir()) == []


@pytest.mark.anyio
async def test_도구_태그를_ToolCall로_돌려준다(rig):
    text = '등록할게요<tool_call id="N0">{"name": "a__t", "arguments": {"x": 1}}</tool_call>'
    parts = await _drain(rig.make([{"events": [INIT, delta(text), done(text)]}]), tools=[TOOL])
    assert _text(parts) == "등록할게요"
    end = parts[-1]
    assert end.text == "등록할게요" and end.tool_calls[0].name == "a__t" and json.loads(end.tool_calls[0].arguments) == {"x": 1}


@pytest.mark.anyio
async def test_글_조각이_없어도_결과_글을_쓴다(rig):
    parts = await _drain(rig.make([{"events": [INIT, done("한 번에 온 답")]}]))
    assert parts[-1].text == "한 번에 온 답"


@pytest.mark.anyio
async def test_시작_정보에_도구가_있으면_멈춘다(rig):
    llm = rig.make([{"events": [{**INIT, "tools": ["Bash"]}, delta("x")], "hang": True}])
    with pytest.raises(LLMError) as e:
        await _drain(llm)
    assert e.value.retryable is False and "안전 검사" in str(e.value) and "Bash" in str(e.value)
    assert _gone(rig.calls()[0]["pid"])


@pytest.mark.anyio
async def test_시작_정보_없이_글이_오면_멈춘다(rig):
    with pytest.raises(LLMError) as e:
        await _drain(rig.make([{"events": [delta("먼저 온 글"), INIT, done("x")]}]))
    assert e.value.retryable is False and "안전 검사" in str(e.value)


@pytest.mark.anyio
async def test_시작_정보_없이_끝나면_멈춘다(rig):
    with pytest.raises(LLMError) as e:
        await _drain(rig.make([{"events": [done("x")]}]))
    assert e.value.retryable is False and "안전 검사" in str(e.value)


@pytest.mark.anyio
async def test_시작_정보에_도구_칸이_없으면_멈춘다(rig):
    with pytest.raises(LLMError) as e:
        await _drain(rig.make([{"events": [{"type": "system", "subtype": "init", "mcp_servers": []}, done("x")]}]))
    assert e.value.retryable is False and "안전 검사" in str(e.value)


@pytest.mark.anyio
async def test_도구_시작_조각이_오면_바로_멈춘다(rig):
    start = {"type": "stream_event", "event": {"type": "content_block_start",
             "content_block": {"type": "tool_use", "name": "Bash"}}}
    with pytest.raises(LLMError) as e:
        await _drain(rig.make([{"events": [INIT, start], "hang": True}]))
    assert e.value.retryable is False and "Bash" in str(e.value) and _gone(rig.calls()[0]["pid"])


@pytest.mark.anyio
async def test_서버_도구_호출도_멈춘다(rig):
    use = {"type": "assistant", "message": {"content": [{"type": "server_tool_use", "name": "web_search"}]}}
    with pytest.raises(LLMError) as e:
        await _drain(rig.make([{"events": [INIT, use, done("x")]}]))
    assert e.value.retryable is False and "web_search" in str(e.value)


@pytest.mark.anyio
async def test_MCP가_있으면_멈춘다(rig):
    with pytest.raises(LLMError) as e:
        await _drain(rig.make([{"events": [{**INIT, "mcp_servers": [{"name": "x"}]}]}]))
    assert e.value.retryable is False and "안전 검사" in str(e.value)


@pytest.mark.anyio
async def test_실행_중_tool_use가_오면_멈춘다(rig):
    use = {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash"}]}}
    llm = rig.make([{"events": [INIT, use, delta("계속")], "hang": True}])
    with pytest.raises(LLMError) as e:
        await _drain(llm)
    assert e.value.retryable is False and _gone(rig.calls()[0]["pid"])


@pytest.mark.anyio
async def test_허용_목록의_도구는_통과하고_밖의_도구는_멈춘다(rig):
    read = {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Read"}]}}
    bash = {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Bash"}]}}
    init = {**INIT, "tools": ["Read", "Grep"]}
    ok = await _drain(rig.make([{"events": [init, read, done("읽음")]}], allowed_tools=("Read", "Grep")))
    assert ok[-1].text == "읽음" and _value(rig.calls()[0]["argv"], "--tools") == "Read,Grep"
    with pytest.raises(LLMError) as e:
        await _drain(rig.make([{"events": [init, bash]}], allowed_tools=("Read", "Grep")))
    assert e.value.retryable is False


@pytest.mark.anyio
async def test_별칭을_바꾸면_다음_호출부터_쓴다(rig):
    llm = rig.make([{"events": [INIT, done("x")]}])
    assert llm.model == "claude-cli/sonnet"
    llm.set_alias("haiku")
    assert llm.model == "claude-cli/haiku"
    await _drain(llm)
    assert _value(rig.calls()[0]["argv"], "--model") == "haiku"
    with pytest.raises(ValueError):
        llm.set_alias("gpt")


@pytest.mark.anyio
async def test_로그인_이메일을_답과_도구_인자에서_가린다(rig):
    text = 'me@exam'
    rest = 'ple.invalid 보고<tool_call id="N0">{"name": "a__t", "arguments": {"b": "me@example.invalid"}}</tool_call>'
    parts = await _drain(rig.make([{"events": [INIT, delta(text), delta(rest), done(text + rest)]}]), tools=[TOOL])
    assert "me@example.invalid" not in _text(parts) and "[가림]" in _text(parts)
    assert "me@example.invalid" not in parts[-1].text
    assert json.loads(parts[-1].tool_calls[0].arguments) == {"b": "[가림]"}


@pytest.mark.anyio
async def test_대문자_이메일과_인자의_경로도_가린다(rig):
    empty = rig.tmp / "empty"
    args = json.dumps({"p": str(empty), "m": "ME@EXAMPLE.INVALID"})
    text = f'<tool_call id="N0">{{"name": "a__t", "arguments": {args}}}</tool_call>'
    parts = await _drain(rig.make([{"events": [INIT, delta(text), done(text)]}]), tools=[TOOL])
    assert json.loads(parts[-1].tool_calls[0].arguments) == {"p": "[가림]", "m": "[가림]"}


@pytest.mark.anyio
async def test_계정을_한_번도_못_읽으면_실행하지_않는다(rig):
    with pytest.raises(LLMError) as e:
        await _drain(rig.make([{"events": [INIT, delta("me@example.invalid"), done()]}], auth_raw="not json"))
    assert e.value.retryable is True and "계정" in str(e.value)
    assert not rig.record.exists()


@pytest.mark.anyio
async def test_계정을_못_읽게_돼도_마지막_이메일을_가린다(rig):
    run = {"events": [INIT, delta("me@example.invalid 보고"), done()]}
    llm = rig.make([run], auth={"loggedIn": True, "email": "me@example.invalid"})
    await _drain(llm)
    plan = rig.tmp / "plan.json"
    data = json.loads(plan.read_text(encoding="utf-8"))
    data["auth_raw"] = "not json"
    plan.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    llm._auth_cache = None
    parts = await _drain(llm)
    assert "me@example.invalid" not in parts[-1].text and "[가림]" in parts[-1].text


@pytest.mark.anyio
async def test_제공하지_않은_도구의_태그는_실행되지_않는다(rig):
    text = '<tool_call id="N0">{"name": "b__secret", "arguments": {}}</tool_call>'
    parts = await _drain(rig.make([{"events": [INIT, delta(text), done(text)]}]), tools=[TOOL])
    assert parts[-1].tool_calls == []


@pytest.mark.anyio
async def test_임의값이_지시문_입력_태그에_같게_들어간다(rig):
    await _drain(rig.make([{"events": [INIT, done("x")]}]), tools=[TOOL])
    call = rig.calls()[0]
    assert '<tool_call id="N0">' in call["system"] and "msg-N0" in call["stdin"]


@pytest.mark.anyio
async def test_작업_폴더_경로를_가린다(rig):
    empty = rig.tmp / "empty"
    parts = await _drain(rig.make([{"events": [INIT, delta(f"폴더 {empty}"), done()]}]))
    assert str(empty) not in parts[-1].text and "[가림]" in parts[-1].text


@pytest.mark.anyio
async def test_must_call이면_도구가_없을_때_한_번_다시_묻는다(rig):
    tag = '<tool_call id="N0">{"name": "a__t", "arguments": {}}</tool_call>'
    llm = rig.make([{"events": [INIT, delta("찾아봤어요"), done("찾아봤어요")]},
                    {"events": [INIT, delta(tag), done(tag)]}])
    parts = await _drain(llm, tools=[TOOL], meta={"tool_choice": "required"})
    assert _text(parts) == "" and parts[-1].tool_calls[0].name == "a__t"
    calls = rig.calls()
    assert len(calls) == 2 and "반드시" in calls[0]["system"]


@pytest.mark.anyio
async def test_must_call이_두_번_다_없으면_글을_돌려준다(rig):
    llm = rig.make([{"events": [INIT, delta("없어요"), done("없어요")]}])
    parts = await _drain(llm, tools=[TOOL], meta={"tool_choice": "required"})
    assert parts[-1].text == "없어요" and parts[-1].tool_calls == [] and _text(parts) == "없어요"


@pytest.mark.anyio
async def test_거짓_호출만_있으면_오류다(rig):
    fake = '<invoke name="Bash">ls</invoke>'
    with pytest.raises(LLMError) as e:
        await _drain(rig.make([{"events": [INIT, delta(fake), done(fake)]}]))
    assert e.value.retryable is False


@pytest.mark.anyio
async def test_실행_파일이_없으면_설치를_안내한다(tmp_path):
    llm = CliLLM([str(tmp_path / "없는파일.exe")], workdir=tmp_path / "empty", env=dict(os.environ))
    with pytest.raises(LLMError) as e:
        await _drain(llm)
    assert e.value.retryable is True and "설치" in str(e.value)


@pytest.mark.anyio
async def test_로그인이_안_됐으면_명령을_안내한다(rig):
    llm = rig.make([{"events": [INIT, failed("Not logged in")]}], auth={"loggedIn": False})
    with pytest.raises(LLMError) as e:
        await _drain(llm)
    assert e.value.retryable is True and "claude auth login" in str(e.value)


@pytest.mark.anyio
async def test_한도_거절이면_풀리는_시각을_알린다(rig):
    limit = {"type": "rate_limit_event", "rate_limit_info": {"status": "rejected", "resetsAt": 1793858400}}
    with pytest.raises(LLMError) as e:
        await _drain(rig.make([{"events": [INIT, limit, failed("limit")]}]))
    want = time.strftime("%m/%d %H:%M", time.localtime(1793858400))
    assert e.value.retryable is True and "한도" in str(e.value) and want in str(e.value)


@pytest.mark.anyio
async def test_허용된_한도_이벤트는_답을_막지_않는다(rig):
    limit = {"type": "rate_limit_event", "rate_limit_info": {"status": "allowed", "resetsAt": 1793858400}}
    assert (await _drain(rig.make([{"events": [INIT, limit, done("답")]}])))[-1].text == "답"


@pytest.mark.anyio
async def test_비정상_종료는_종료_코드와_끝부분을_알린다(rig):
    with pytest.raises(LLMError) as e:
        await _drain(rig.make([{"events": [INIT], "exit": 3, "stderr": "boom"}]))
    assert e.value.retryable is True and "3" in str(e.value) and "boom" in str(e.value)


@pytest.mark.anyio
async def test_시간_초과면_프로세스를_끝낸다(rig):
    with pytest.raises(LLMError) as e:
        await _drain(rig.make([{"events": [INIT], "hang": True}], timeout=3))
    assert "초" in str(e.value) and _gone(rig.calls()[0]["pid"])


@pytest.mark.anyio
async def test_글이_계속_오면_대기_한도를_넘겨도_끊지_않는다(rig):
    events = [INIT, delta("하"), delta("나"), delta("둘"), delta("셋"), done()]
    parts = await _drain(rig.make([{"events": events, "delay": 0.8}], timeout=2.5))
    assert parts[-1].text == "하나둘셋"


@pytest.mark.anyio
async def test_전체_한도를_넘으면_글이_와도_끝낸다(rig):
    events = [INIT] + [delta("x")] * 30
    with pytest.raises(LLMError) as e:
        await _drain(rig.make([{"events": events, "delay": 0.3}], timeout=5, total_timeout=2.5))
    assert "초" in str(e.value) and _gone(rig.calls()[0]["pid"])


@pytest.mark.anyio
async def test_중간에_닫으면_프로세스를_끝낸다(rig):
    stream = rig.make([{"events": [INIT, delta("첫 조각")], "hang": True}]).stream(USER, [])
    assert await stream.__anext__() == "첫 조각"
    pid = rig.calls()[0]["pid"]
    assert _alive(pid)
    await stream.aclose()
    assert _gone(pid)


@pytest.mark.anyio
async def test_JSON이_아닌_줄은_건너뛴다(rig):
    parts = await _drain(rig.make([{"events": ["A new version is available", INIT, delta("답"), done("답")]}]))
    assert parts[-1].text == "답"


@pytest.mark.anyio
async def test_긴_지시문도_실행된다(rig):
    long = "가" * 40_000
    await _drain(rig.make([{"events": [INIT, done("x")]}]), [{"role": "system", "content": long}, USER[1]])
    call = rig.calls()[0]
    assert call["system"].startswith(long) and long not in " ".join(call["argv"])


@pytest.mark.anyio
async def test_한글_공백_경로에서_실행된다(tmp_path):
    home = tmp_path / "앱 폴더"
    home.mkdir()
    fake = home / "가짜 클로드.py"
    shutil.copy(FAKE, fake)
    rig = Rig(home)
    parts = await _drain(rig.make([{"events": [INIT, delta("답"), done("답")]}], fake=fake, workdir=home / "빈 곳"))
    assert parts[-1].text == "답" and Path(rig.calls()[0]["cwd"]).name == "빈 곳"


def test_probe는_로그인_상태를_돌려준다(rig):
    got = rig.make([{}], auth={"loggedIn": True, "email": "me@example.invalid"}).probe()
    assert got["ok"] is True and got["where"] == "내 PC" and got["name"] == "claude-cli/sonnet"
    assert "me@example.invalid" not in json.dumps(got, ensure_ascii=False)


def test_probe는_로그인이_안_되면_ok가_거짓이다(rig):
    got = rig.make([{}], auth={"loggedIn": False}).probe()
    assert got["ok"] is False and "claude auth login" in got["message"]


def test_probe는_실행_파일이_없으면_설치를_안내한다(tmp_path):
    got = CliLLM([str(tmp_path / "없는파일.exe")], workdir=tmp_path / "empty", env=dict(os.environ)).probe()
    assert got["ok"] is False and "설치" in got["message"]


def test_logged_in은_상태를_돌려준다(rig):
    assert rig.make([{}], auth={"loggedIn": True}).logged_in() is True
    assert rig.make([{}], auth={"loggedIn": False}).logged_in() is False


def _found(_):
    return "C:/x/claude.exe"


def test_LLM_CLI_TOOLS는_읽기_도구만_받는다():
    from agent_host.cli_llm import cli_from_env

    assert cli_from_env({"LLM_CLI_TOOLS": "Read,Grep,Glob"}, which=_found).allowed_tools == ("Read", "Grep", "Glob")
    assert cli_from_env({"LLM_CLI_TOOLS": " Read , Grep "}, which=_found).allowed_tools == ("Read", "Grep")
    assert cli_from_env({}, which=_found).allowed_tools == ()
    with pytest.raises(ValueError):
        cli_from_env({"LLM_CLI_TOOLS": "Read,Bash"}, which=_found)


def test_기본_별칭은_sonnet이다():
    from agent_host.cli_llm import DEFAULT_ALIAS

    assert DEFAULT_ALIAS == "sonnet"


def test_대기_한도_기본값은_출력_끊김_240초_전체_1200초다():
    llm = CliLLM(["claude"])
    assert llm.timeout == 240 and llm.total_timeout == 1200
