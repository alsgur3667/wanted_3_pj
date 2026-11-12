"""에이전트에게 보내는 프롬프트. 조각으로 쌓아 무엇이 얼마나 들어갔는지 기록할 수 있게 한다.

버전은 고정 글의 해시다. 이슈 · 계획 · 지적 같은 자료가 바뀌어도 같고, 틀을 고치면 저절로 바뀐다.
사람이 올리는 번호를 쓰면 빠뜨리기 쉽다.
"""

from __future__ import annotations

import hashlib

VERSION_LENGTH = 12
MARK = "<경계>"


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class Prompt:
    def __init__(self, name: str, marks=()):
        self.name = name
        self._marks = [m for m in marks if m]    # 호출마다 달라지는 경계 표시는 틀이 아니다
        self._parts: list[tuple[str, str, str, int | None, bool]] = []

    def fixed(self, text: str, when: bool = True) -> "Prompt":
        """when 이 거짓이면 보내지 않는다. 그래도 틀이므로 버전에는 들어간다."""
        self._parts.append(("fixed", "fixed", text, None, bool(when)))
        return self

    def data(self, part: str, text: str, cut_from: int | None = None, when: bool = True) -> "Prompt":
        self._parts.append((part, "data", text, cut_from, bool(when)))
        return self

    @property
    def text(self) -> str:
        return "".join(x[2] for x in self._parts if x[4])

    def part_text(self, name: str) -> str:
        return "".join(x[2] for x in self._parts if x[0] == name and x[4])

    @property
    def chars(self) -> int:
        return len(self.text)

    @property
    def sha256(self) -> str:
        return _sha(self.text)

    @property
    def version(self) -> str:
        template = "\0".join(self._template(x) for x in self._parts)
        return _sha(template)[:VERSION_LENGTH]

    def _template(self, part: tuple) -> str:
        name, kind, text = part[:3]
        if kind == "data":
            return f"[{name}]"
        for mark in self._marks:
            text = text.replace(mark, MARK)
        return text

    @property
    def parts(self) -> list[dict]:
        rows = []
        for part, kind, text, cut_from, when in self._parts:
            if not when:
                continue
            row = {"part": part, "kind": kind, "chars": len(text), "sha256": _sha(text)}
            if cut_from is not None:
                row["cut_from"] = cut_from
            rows.append(row)
        return rows
