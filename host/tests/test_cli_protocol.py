"""CLI 모델의 글 처리: 대화 → 프롬프트, 도구 태그 해석, 값 가리기."""

from __future__ import annotations

import json

from agent_host.cli_protocol import Scrubber, ToolTagFilter, render_prompt

SEARCH = {"type": "function", "function": {"name": "tracker__search_tasks", "description": "찾기",
          "parameters": {"type": "object", "properties": {"query": {"type": "string"}}}}}


def test_대화와_도구_결과를_역할을_표시해_합친다():
    system, body = render_prompt([
        {"role": "system", "content": "너는 매니저"},
        {"role": "user", "content": "쿠폰 찾아 줘"},
        {"role": "assistant", "content": None, "tool_calls": [{"id": "c1", "type": "function",
            "function": {"name": "tracker__search_tasks", "arguments": "{\"query\":\"쿠폰\"}"}}]},
        {"role": "tool", "tool_call_id": "c1", "content": "#8 열림"},
    ], [SEARCH])
    assert system.startswith("너는 매니저") and "tracker__search_tasks" in system and "<tool_call>" in system
    assert body.index("[user] 쿠폰 찾아 줘") < body.index("<tool_call>") < body.index("[tool tracker__search_tasks] #8 열림")


def test_도구가_없으면_형식_안내를_넣지_않는다():
    system, _ = render_prompt([{"role": "system", "content": "분류"}, {"role": "user", "content": "x"}], [])
    assert system == "분류"


def test_must_call이면_강제_문장이_들어간다():
    assert "반드시" in render_prompt([{"role": "user", "content": "x"}], [SEARCH], must_call=True)[0]


def test_must_call이어도_도구가_없으면_강제하지_않는다():
    assert "반드시" not in render_prompt([{"role": "user", "content": "x"}], [], must_call=True)[0]


def _run(*chunks):
    f = ToolTagFilter()
    shown = "".join(f.feed(c) for c in chunks)
    tail, calls, faked = f.finish()
    return shown + tail, calls, faked


def test_글과_태그를_나눈다():
    text, calls, _ = _run('등록할게요.\n<tool_call>{"name": "a__t", "arguments": {"x": 1}}</tool_call>')
    assert text.strip() == "등록할게요."
    assert calls[0].name == "a__t" and json.loads(calls[0].arguments) == {"x": 1} and calls[0].id.startswith("cli_")


def test_여러_호출을_순서대로_받고_id가_다르다():
    _, calls, _ = _run('<tool_call>{"name":"a","arguments":{}}</tool_call><tool_call>{"name":"b","arguments":{}}</tool_call>')
    assert [c.name for c in calls] == ["a", "b"] and calls[0].id != calls[1].id


def test_태그가_조각나도_글자가_새지_않는다():
    text, calls, _ = _run("앞", "<to", 'ol_call>{"name":"a__t",', '"arguments":{}}</tool', "_call>뒤")
    assert text == "앞뒤" and calls[0].name == "a__t"


def test_꺾쇠로_시작해도_태그가_아니면_글이다():
    assert _run("a <b> c", " < d")[0] == "a <b> c < d"


def test_인자가_깨지면_원문을_넘긴다():
    _, calls, _ = _run('<tool_call>{"name": "a__t", "arguments": {"x": }}</tool_call>')
    assert calls[0].name == "a__t" and calls[0].arguments == '{"x": }'


def test_이름을_못_찾는_태그는_글로_돌려준다():
    text, calls, _ = _run("형식은 <tool_call>예시</tool_call> 입니다")
    assert calls == [] and "<tool_call>예시</tool_call>" in text


def test_거짓_도구_호출_글을_지운다():
    text, calls, faked = _run('확인합니다 <invoke name="Bash"><parameter name="c">ls</parameter></invoke>끝')
    assert text == "확인합니다 끝" and calls == [] and faked is True


def test_function_calls_블록도_지운다():
    text, _, faked = _run("앞<function_calls><invoke name=\"x\"></invoke></function_calls>뒤")
    assert text == "앞뒤" and faked is True


def test_닫히지_않은_태그는_finish에서_글로_돌려준다():
    assert "<tool_call>{" in _run("<tool_call>{")[0]


def test_닫히지_않은_거짓_호출은_버린다():
    text, _, faked = _run('앞<invoke name="Bash">ls')
    assert text == "앞" and faked is True


def test_값이_조각나도_가린다():
    s = Scrubber(["me@example.invalid"])
    assert s.feed("보고자 me@exam") + s.feed("ple.invalid 끝") + s.flush() == "보고자 [가림] 끝"
    assert s.clean('{"b":"me@example.invalid"}') == '{"b":"[가림]"}'


def test_값의_앞부분이_아니면_글을_바로_내보낸다():
    s = Scrubber(["C:/Users/매우/긴/작업/폴더/경로/cli-empty"])
    assert s.feed("안녕") == "안녕"
    assert s.feed(" C:/Us") == " "     # 값의 앞부분은 다음 조각까지 잡아 둔다
    assert s.feed("er 끝") == "C:/User 끝"


def test_빈_값은_가리지_않는다():
    s = Scrubber(["", None])
    assert s.feed("그대로") + s.flush() == "그대로"
