"""이슈 본문 형식 — LLM 은 칸(현상 · 재현 방법 …)만 채우고, 본문 모양은 코드가 형식으로 만든다.

10/27 지시문 녹화: create_task 는 «body 는 무엇을 · 왜 · 확인 방법»만 알려 줘서 이슈마다 본문 모양이 달랐다.
회의록(minutes.py)과 같은 방식으로 칸을 받아 코드가 채운다. 형식은 팀마다 바꿀 수 있다.
우선순위: 앱의 프로젝트 설정 > 팀 저장소 `.agency/team.yaml` 의 issue_format > 아래 기본값.

형식은 글이고 `{칸 이름}` 자리에 값이 들어간다. 값이 없는 칸은 «확인 필요»로 채운다(지어내지 않게).
"""

from __future__ import annotations

import re

UNKNOWN = "확인 필요"
REQUESTER = "요청한 사람"   # 모델이 아니라 코드가 채운다(말한 사람)

_COMMON = """
## 요청
- 요청한 사람: {요청한 사람}
- 담당: {담당}
- 기한: {기한}

## 근거(요청 원문)
{근거}
"""

DEFAULT_FORMATS = {
    "bug": """## 현상
{현상}

## 어디서
- 화면: {화면}
- 환경: {환경}

## 재현 방법
{재현 방법}

## 빈도
{빈도}

## 기대 결과
{기대 결과}
""" + _COMMON,
    "feature": """## 하고 싶은 일
{하고 싶은 일}

## 화면
{화면}

## 이유
{이유}
""" + _COMMON,
    "design": """## 화면
{화면}

## 지금 모습
{지금 모습}

## 바라는 모습
{바라는 모습}

## 이유
{이유}
""" + _COMMON,
}

KIND_NAMES = {"bug": "버그", "feature": "기능", "design": "디자인"}
_ALIASES = {"버그": "bug", "오류": "bug", "기능": "feature", "기능 요청": "feature", "디자인": "design"}
_SLOT = re.compile(r"\{([^{}\n]+)\}")


def kind_of(kind: str) -> str:
    k = (kind or "").strip().lower()
    k = _ALIASES.get(k, k)
    if k not in DEFAULT_FORMATS:
        raise ValueError(f"kind 는 bug · feature · design 중 하나다(받은 값: «{kind}»)")
    return k


def field_names(template: str) -> list[str]:
    """형식에 나온 칸 이름(처음 나온 순서, 겹치면 한 번)."""
    return list(dict.fromkeys(m.strip() for m in _SLOT.findall(template)))


def render(template: str, fields: dict, requester: str) -> str:
    values = {str(k).strip(): str(v).strip() for k, v in (fields or {}).items() if str(v).strip()}
    values[REQUESTER] = requester
    names = field_names(template)
    body = _SLOT.sub(lambda m: values.get(m.group(1).strip(), UNKNOWN), template).strip()
    extra = [f"- {k}: {v}" for k, v in values.items() if k not in names and k != REQUESTER]
    return body + ("\n\n## 그 밖에\n" + "\n".join(extra) if extra else "")


def merged_formats(project: dict | None, repo: dict | None) -> dict[str, str]:
    """종류마다 앱 설정 > 저장소 파일 > 기본값. 비어 있는 형식은 없는 것으로 본다."""
    out = dict(DEFAULT_FORMATS)
    for source in (repo or {}, project or {}):
        for kind, template in source.items():
            if kind in out and isinstance(template, str) and template.strip():
                out[kind] = template
    return out


def custom_fields_line(formats: dict[str, str]) -> str:
    """기본값과 다른 형식이 있으면 팀 맥락에 넣을 한 줄(모델이 팀 칸 이름을 알게). 없으면 빈 글."""
    parts = [f"{KIND_NAMES[k]}({k}) — {', '.join(n for n in field_names(t) if n != REQUESTER)}"
             for k, t in formats.items() if t != DEFAULT_FORMATS[k]]
    return "이슈 칸(팀 형식, create_task 의 fields 이름): " + " / ".join(parts) if parts else ""
