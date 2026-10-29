"""지시문 · 코드 규칙 값을 host/prompts/ 에서 읽는다. 목록과 고치는 법은 host/prompts/README.md.

- 지시문은 .md 파일이다. 맨 위 `---` 사이에 이름 · 판 번호를 두고, 코드가 채우는 빈칸은 `$이름`으로 쓴다.
- 코드 규칙 값(기준 숫자 · 낱말 목록 · 노드 목록)은 같은 폴더의 rules.yaml 이다. 규칙을 어떻게 적용하는지는 코드에 남는다.
"""

from __future__ import annotations

import re
from functools import cache
from pathlib import Path
from string import Template

import yaml

ROOT = Path(__file__).parent.parent / "prompts"


@cache
def _read(name: str) -> tuple[dict, str]:
    raw = (ROOT / f"{name}.md").read_text(encoding="utf-8")
    meta = {}
    if raw.startswith("---\n"):
        head, raw = raw[4:].split("\n---\n", 1)
        meta = yaml.safe_load(head) or {}
    return meta, raw.removesuffix("\n")


def text(name: str, **values: str) -> str:
    """지시문 글. 빈칸($이름)을 values 로 채우고, 채우지 않은 빈칸이 있으면 KeyError."""
    return Template(_read(name)[1]).substitute(values)


def meta(name: str) -> dict:
    return _read(name)[0]


@cache
def rules(name: str) -> dict:
    return yaml.safe_load((ROOT / name / "rules.yaml").read_text(encoding="utf-8")) or {}


@cache
def _sentences(name: str) -> dict:
    return yaml.safe_load((ROOT / name / "sentences.yaml").read_text(encoding="utf-8")) or {}


def sentence(file: str, key: str, /, **values: str) -> str:
    """여러 문장을 코드가 골라 잇는 지시문(팀 맥락)의 한 문장."""
    return Template(_sentences(file)[key]).substitute(values)


def pattern(spec: str | dict) -> re.Pattern:
    """rules.yaml 의 낱말 규칙. 글 하나면 그대로, {pattern, ignore_case} 면 대소문자를 가리지 않게."""
    if isinstance(spec, str):
        return re.compile(spec)
    return re.compile(spec["pattern"], re.I if spec.get("ignore_case") else 0)


def lines(name: str) -> list[str]:
    """한 줄에 하나씩 적은 목록 파일(# 줄 · 빈 줄 제외). 파일이 없으면 빈 목록 — 빠져도 호스트가 뜨게."""
    path = ROOT / name
    if not path.is_file():
        return []
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip() and not line.startswith("#")]
