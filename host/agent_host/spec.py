"""에이전트 규격.

에이전트를 만드는 사람은 평범한 파이썬 함수에 `@tool`만 붙인다. 타입 힌트와
docstring에서 LLM에 보낼 도구 스키마(MCP와 같은 모양: 이름·설명·JSON 스키마)를
만든다. 스키마를 손으로 쓰면 함수와 어긋나기 때문이다.
"""

from __future__ import annotations

import inspect
import typing
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, Field, create_model

SettingType = Literal["text", "folders", "choice", "bool"]


@dataclass(frozen=True)
class Setting:
    key: str
    label: str
    type: SettingType
    required: bool = False
    default: Any = None
    choices: tuple[str, ...] = ()


@dataclass
class ToolContext:
    """도구가 받는 실행 환경. `state`는 호스트가 살아 있는 동안 에이전트별로 유지된다.

    `project` · `author`는 지금 대화의 프로젝트와 말한 사람, `services`는 보관소 · 채널에 쓰는 창구다
    (프로젝트 밖 대화와 시험에서는 비어 있다).
    """

    settings: dict
    state: dict
    project: dict | None = None
    author: str | None = None
    services: Any = None
    turn: dict | None = None  # 이 턴의 재료(회의 정리: {"transcript": 받아쓴 글 · 붙인 메모, "duration": 녹음 길이})


class ToolError(Exception):
    """사용자에게 그대로 보여줄 실패. 그 밖의 예외는 버그로 취급한다."""


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict
    func: Callable
    requires_approval: bool
    preview: Callable | None
    args_model: type[BaseModel]


def tool(func=None, *, requires_approval: bool = False, preview: Callable | None = None):
    """함수를 도구로 표시한다. 함수 자체는 바꾸지 않고 `__tool_spec__`만 붙인다."""

    def mark(fn: Callable) -> Callable:
        model = _args_model(fn)
        fn.__tool_spec__ = ToolSpec(
            name=fn.__name__,
            description=inspect.getdoc(fn) or "",
            parameters=_schema(model),
            func=fn,
            requires_approval=requires_approval,
            preview=preview,
            args_model=model,
        )
        return fn

    return mark(func) if func is not None else mark


@dataclass(frozen=True)
class Agent:
    id: str
    name: str
    description: str
    settings: list[Setting] = field(default_factory=list)
    tools: list[Callable] = field(default_factory=list)

    def tool_specs(self) -> list[ToolSpec]:
        specs = []
        for fn in self.tools:
            spec = getattr(fn, "__tool_spec__", None)
            if spec is None:
                raise TypeError(f"{getattr(fn, '__name__', fn)}에 @tool이 없다")
            specs.append(spec)
        return specs


def _args_model(fn: Callable) -> type[BaseModel]:
    hints = typing.get_type_hints(fn)
    params = list(inspect.signature(fn).parameters.values())[1:]  # 첫 인자는 ctx
    fields = {}
    for p in params:
        annotation = hints.get(p.name, Any)
        if p.default is inspect.Parameter.empty:
            fields[p.name] = (annotation, ...)
        elif isinstance(p.default, (list, dict, set)):
            # 가변 기본값을 공유하면 호출끼리 값이 섞인다
            fields[p.name] = (annotation, Field(default_factory=type(p.default)))
        else:
            fields[p.name] = (annotation, p.default)
    return create_model(f"{fn.__name__}_args", **fields)


def _schema(model: type[BaseModel]) -> dict:
    schema = model.model_json_schema()
    defs = schema.pop("$defs", {})
    if defs:
        # 서버 모델(vLLM)이 $ref를 따라가지 못할 수 있어 중첩 모델을 제자리에 펼친다
        schema = _inline(schema, defs)
    schema.pop("title", None)
    for prop in schema.get("properties", {}).values():
        prop.pop("title", None)
    schema.setdefault("properties", {})
    return schema


def _inline(node: Any, defs: dict) -> Any:
    """`{"$ref": "#/$defs/X"}`를 X의 정의로 바꾼다. 펼친 모델의 title은 뺀다. 자기 참조 모델은 쓰지 않는다."""
    if isinstance(node, list):
        return [_inline(v, defs) for v in node]
    if not isinstance(node, dict):
        return node
    if "$ref" in node:
        resolved = _inline(defs[node["$ref"].rsplit("/", 1)[-1]], defs)
        resolved.pop("title", None)
        for prop in resolved.get("properties", {}).values():
            prop.pop("title", None)
        return {**resolved, **{k: _inline(v, defs) for k, v in node.items() if k != "$ref"}}
    return {k: _inline(v, defs) for k, v in node.items()}
