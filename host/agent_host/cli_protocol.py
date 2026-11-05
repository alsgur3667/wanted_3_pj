"""CLI 모델의 글 처리: 대화 → 프롬프트, 답에서 도구 호출 찾기, 값 가리기. 프로세스와 무관하다.

CLI 는 호스트의 도구를 모르므로, 도구 설명과 호출 형식을 지시문에 넣고 답의 `<tool_call>` 태그를 `ToolCall` 로 바꾼다.
글자가 흘러오는 동안에도 태그가 사용자에게 보이지 않아야 해서, JSON 답 대신 태그를 쓴다.
설계: docs/superpowers/specs/2026-11-05-one-click-local-cli-design.md 7-1
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Iterable

from agent_host.llm import ToolCall

TOOL_OPEN, TOOL_CLOSE = "<tool_call>", "</tool_call>"
# 모델이 실행할 수 없는 도구를 부르는 척 쓴 글(실행되지 않지만 그대로 두면 사용자에게 보인다)
FAKE_BLOCKS = {"<function_calls": "</function_calls>", "<invoke": "</invoke>"}
_CLOSES = {TOOL_OPEN: TOOL_CLOSE, **FAKE_BLOCKS}
_NAME = re.compile(r'"name"\s*:\s*"([^"]+)"')
_ARGS = re.compile(r'"arguments"\s*:\s*(.*)\}\s*$', re.DOTALL)
MASKED = "[가림]"

TOOL_RULES = """

## 쓸 수 있는 도구
{tools}

## 도구 부르는 법
도구는 네가 직접 실행하지 않는다. 호스트가 실행하고 다음 차례에 `[tool 이름] 결과` 로 알려 준다.
사용자에게 할 말은 그냥 글로 쓴다. 도구를 부를 때는 말 뒤에 줄을 바꿔 아래 형식으로 쓴다. 여러 개를 불러도 된다.
<tool_call>{{"name": "도구 이름", "arguments": {{"인자": "값"}}}}</tool_call>
도구가 필요 없으면 이 형식을 쓰지 않는다. 위 목록에 없는 도구는 부르지 않는다."""
MUST_CALL = "\n이번 답에서는 도구를 반드시 하나 이상 부른다."


def _tool_line(tool: dict) -> str:
    f = tool.get("function") or {}
    return f"- {f.get('name')}: {f.get('description') or ''}\n  인자: {json.dumps(f.get('parameters') or {}, ensure_ascii=False)}"


def render_prompt(messages: list[dict], tools: list[dict], must_call: bool = False) -> tuple[str, str]:
    """(지시문, 표준 입력 글). 지난 대화는 역할을 표시해 한 글로 합친다."""
    system = "\n\n".join(m.get("content") or "" for m in messages if m.get("role") == "system")
    if tools:
        system += TOOL_RULES.format(tools="\n".join(_tool_line(t) for t in tools))
        if must_call:
            system += MUST_CALL
    names: dict[str, str] = {}
    parts: list[str] = []
    for m in messages:
        role = m.get("role")
        if role == "system":
            continue
        if role == "tool":
            parts.append(f"[tool {names.get(m.get('tool_call_id'), '?')}] {m.get('content') or ''}")
            continue
        lines = [m.get("content")] if m.get("content") else []
        for call in m.get("tool_calls") or []:
            f = call.get("function") or {}
            names[call.get("id")] = f.get("name")
            lines.append(f'{TOOL_OPEN}{{"name": {json.dumps(f.get("name"))}, "arguments": {f.get("arguments") or "{}"}}}{TOOL_CLOSE}')
        parts.append(f"[{role}] " + "\n".join(lines))
    return system, "\n\n".join(parts)


def _parse_call(inner: str) -> ToolCall | None:
    """태그 안의 글 → ToolCall. 인자가 깨졌으면 원문을 넘긴다(오케스트레이터가 오류로 돌려준다). 이름이 없으면 None."""
    new_id = f"cli_{uuid.uuid4().hex[:12]}"
    try:
        data = json.loads(inner)
    except ValueError:
        name, args = _NAME.search(inner), _ARGS.search(inner)
        if not name:
            return None
        return ToolCall(new_id, name.group(1), args.group(1).strip() if args else "{}")
    if not isinstance(data, dict) or not isinstance(data.get("name"), str):
        return None
    args = data.get("arguments", {})
    return ToolCall(new_id, data["name"], args if isinstance(args, str) else json.dumps(args, ensure_ascii=False))


class ToolTagFilter:
    """흘러오는 글에서 보여도 되는 글만 내보내고 도구 호출을 모은다. 태그가 조각나 와도 글자가 새지 않는다."""

    def __init__(self) -> None:
        self._buf = ""
        self._open: str | None = None   # 지금 안에 있는 태그
        self.calls: list[ToolCall] = []
        self.faked = False

    def feed(self, text: str) -> str:
        self._buf += text
        out: list[str] = []
        while True:
            if self._open is None:
                hits = [(self._buf.find(t), t) for t in _CLOSES if t in self._buf]
                if not hits:
                    keep = self._partial_open_len()
                    cut = len(self._buf) - keep
                    out.append(self._buf[:cut])
                    self._buf = self._buf[cut:]
                    return "".join(out)
                at, tag = min(hits)
                out.append(self._buf[:at])
                self._buf, self._open = self._buf[at:], tag
            close = _CLOSES[self._open]
            end = self._buf.find(close)
            if end == -1:
                return "".join(out)
            block, self._buf = self._buf[:end + len(close)], self._buf[end + len(close):]
            out.append(self._finish_block(block))
            self._open = None

    def _partial_open_len(self) -> int:
        """버퍼 끝이 여는 태그의 앞부분이면 그 길이(다음 조각까지 잡아 둔다)."""
        for size in range(min(len(self._buf), max(map(len, _CLOSES)) - 1), 0, -1):
            tail = self._buf[-size:]
            if any(tag.startswith(tail) for tag in _CLOSES):
                return size
        return 0

    def _finish_block(self, block: str) -> str:
        if self._open != TOOL_OPEN:
            self.faked = True
            return ""
        call = _parse_call(block[len(TOOL_OPEN):-len(TOOL_CLOSE)])
        if call is None:
            return block     # 태그라는 글자를 언급한 것뿐이다
        self.calls.append(call)
        return ""

    def finish(self) -> tuple[str, list[ToolCall], bool]:
        """(남은 글, 호출, 거짓 호출을 지웠는지). 닫히지 않은 도구 태그는 글로, 닫히지 않은 거짓 호출은 버린다."""
        tail, self._buf = self._buf, ""
        if self._open in FAKE_BLOCKS:
            self.faked, tail = True, ""
        self._open = None
        return tail, self.calls, self.faked


class Scrubber:
    """글에서 값을 가린다. 값이 두 조각에 걸쳐 와도 가리도록 꼬리를 잡아 둔다."""

    def __init__(self, secrets: Iterable[str | None]) -> None:
        self._secrets = sorted({s for s in secrets if s}, key=len, reverse=True)
        self._buf = ""

    def _partial_len(self) -> int:
        """버퍼 끝이 어떤 값의 앞부분이면 그 길이. 값과 상관없는 글은 잡아 두지 않아야 글자가 바로 흐른다."""
        longest = max((len(s) for s in self._secrets), default=1) - 1
        for size in range(min(len(self._buf), longest), 0, -1):
            tail = self._buf[-size:]
            if any(s.startswith(tail) for s in self._secrets):
                return size
        return 0

    def clean(self, text: str) -> str:
        for s in self._secrets:
            text = text.replace(s, MASKED)
        return text

    def feed(self, text: str) -> str:
        self._buf = self.clean(self._buf + text)
        cut = len(self._buf) - self._partial_len()
        out, self._buf = self._buf[:cut], self._buf[cut:]
        return out

    def flush(self) -> str:
        out, self._buf = self.clean(self._buf), ""
        return out
