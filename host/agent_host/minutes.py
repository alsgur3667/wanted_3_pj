"""회의록 확인 · 만들기: 회의 정리 모델이 채운 정해진 칸(JSON)을 코드 규칙으로 고치고, 회의록 글과 할 일 목록을 만든다.

설계: docs/superpowers/specs/2026-10-27-meeting-structured-design.md
- 모델에게 규칙을 글로 다 맡기면 한 줄 더할 때마다 다른 규칙이 깨지고, 실행마다 틀린 항목이 ±3개 흔들렸다(meeting@6 ~ @11).
- 그래서 모델은 항목마다 «칸 · 내용 · 화자 · 근거 문장 · 시각»만 채우고, 이 파일이 근거 · 이름 · 직무 · 담당 · 중복 · 빈 칸을 지킨다.
- 회의록 «할 일(업무별)» 칸과 할 일 카드는 같은 목록에서 만든다(칸을 비우고 카드만 만드는 일이 생기지 않게).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

KINDS = ("결정", "보류", "할 일", "질문")
_DROP = re.compile(r"[\s\.,!?…·~\-—\"'“”‘’()\[\]«»:;]")
SAME_ITEM = 0.6
NO_OWNER = "담당 확인 필요"
MIN_QUOTE = 4   # 이보다 짧은 근거(«네» · «3»)는 어디에나 있어 근거로 치지 않는다
# 사람만 안 정한 일(«담당자 정해지면 · 누가 할지는 다음 회의에서»)은 보류가 아니라 할 일(담당 확인 필요) — 10/27 팀 기준
_OWNER_LATER = re.compile(r"(담당자?\s*(가|는|를)?\s*정해지면|누가\s*할지)")
_COMMIT = re.compile(r"(확인해\s*볼게요|알아\s*볼게요|찾아\s*볼게요|살펴\s*볼게요|확인해\s*보겠|알아보겠|확인할게요)")   # 스스로 맡는 말
_REQUEST = re.compile(r"(주세요|주실\s*수|부탁|해\s*줘)")   # 남에게 시키는 말 — 말한 사람이 담당이 아니다


class MinutesError(ValueError):
    """정해진 칸 모양이 틀렸다. 메시지는 모델에게 그대로 돌려줘 고치게 한다."""


@dataclass
class Minutes:
    title: str
    text: str
    tasks: list[dict] = field(default_factory=list)   # [{title, body, group, owner, due}]
    notes: list[str] = field(default_factory=list)    # 코드가 고친 것(미리보기 · 기록용)


def _norm(text: str) -> str:
    return _DROP.sub("", text or "")


def _grounded(quote: str, transcript: str) -> bool:
    """근거 문장이 받아쓴 글에 있는지. 공백 · 문장부호를 빼고, 길이의 60%(최소 4글자)가 이어서 겹치면 맞다."""
    q, t = _norm(quote), _norm(transcript)
    if len(q) < MIN_QUOTE:
        return False
    need = min(len(q), max(4, int(len(q) * 0.6)))
    return SequenceMatcher(None, q, t, autojunk=False).find_longest_match(0, len(q), 0, len(t)).size >= need


def _seconds(clock: str) -> float | None:
    parts = str(clock or "").strip().split(":")
    try:
        nums = [int(p) for p in parts]
    except ValueError:
        return None
    if len(nums) == 2:
        return nums[0] * 60 + nums[1]
    if len(nums) == 3:
        return nums[0] * 3600 + nums[1] * 60 + nums[2]
    return None


def _check(raw: dict) -> None:
    if not isinstance(raw, dict):
        raise MinutesError("minutes 는 JSON 객체여야 한다")
    if not isinstance(raw.get("items"), list):
        raise MinutesError("items(항목 목록)가 없다. [{kind, text, speaker, quote, time}] 모양으로 채운다")
    for i, item in enumerate(raw["items"]):
        if not isinstance(item, dict):
            raise MinutesError(f"items[{i}] 는 객체여야 한다")
        if item.get("kind") not in KINDS:
            raise MinutesError(f"items[{i}].kind «{item.get('kind')}»는 {' · '.join(KINDS)} 중 하나여야 한다")
        if not str(item.get("text") or "").strip():
            raise MinutesError(f"items[{i}].text(내용)가 비었다")
    if raw.get("speakers") is not None and not isinstance(raw["speakers"], list):
        raise MinutesError("speakers 는 목록이어야 한다")


def _same(a: str, b: str) -> bool:
    a, b = _norm(a), _norm(b)
    if not a or not b:
        return False
    short, long_ = sorted((a, b), key=len)
    if short in long_ and len(short) >= 6 and len(short) / len(long_) >= 0.5:   # 짧은 «쿠폰»이 «쿠폰은 한 장만»을 지우지 않게
        return True
    return SequenceMatcher(None, a, b).ratio() >= SAME_ITEM


def build(raw: dict, transcript: str, roles: list[str], names: list[str], duration: float | None = None,
          titles: dict[str, str] | None = None) -> Minutes:
    """정해진 칸을 확인 · 고쳐 회의록을 만든다. roles: 구성원 직함 목록, names: 구성원 이름, titles: 이름 → 직함."""
    _check(raw)
    notes: list[str] = []
    titles = titles or {}

    # 화자 표: 이름은 받아쓴 글에 있을 때만, 직무는 구성원 직함에 있을 때만
    speakers: dict[int, dict] = {}
    for sp in raw.get("speakers") or []:
        if not isinstance(sp, dict) or not isinstance(sp.get("speaker"), int):
            continue
        name = (sp.get("name") or "").strip() or None
        role = (sp.get("role") or "").strip() or None
        if name and name not in transcript:
            notes.append(f"화자 {sp['speaker']} 이름 «{name}» 지움(받아쓴 글에 없음)")
            name = None
        if role and role not in roles:
            notes.append(f"화자 {sp['speaker']} 직무 «{role}» 지움(구성원 직함에 없음)")
            role = None
        speakers[sp["speaker"]] = {"name": name, "role": role or (titles.get(name) if name else None),
                                   "evidence": (sp.get("evidence") or "").strip(), "guess": name is None}

    def who(n) -> str:
        sp = speakers.get(n) if isinstance(n, int) else None
        if sp and sp["name"]:
            return sp["name"]
        if sp and sp["role"]:
            return f"{sp['role']}(추정)"
        return f"화자 {n}(확인 필요)" if isinstance(n, int) else NO_OWNER

    # 항목: 근거 · 시각 확인
    items = []
    for item in raw["items"]:
        text = str(item["text"]).strip()
        quote = str(item.get("quote") or "")
        sec = _seconds(item.get("time"))
        if duration is None:   # 글 메모: 그 시각이 글에 실제로 있을 때만(모델이 지어낸 시각을 남기지 않게)
            time = item.get("time") if sec is not None and str(item.get("time")) in transcript else None
        else:
            time = item.get("time") if sec is not None and 0 <= sec <= duration + 1 else None
        if item.get("time") and time is None:
            notes.append(f"«{text[:20]}» 시각 {item.get('time')} 지움(녹음 밖)")
        ok = _grounded(quote, transcript)
        if not ok:
            notes.append(f"«{text[:20]}» 근거가 받아쓴 글에 없음")
        items.append({**item, "text": text, "time": time, "grounded": ok})

    for i in items:   # 일은 정했고 사람만 미룬 보류 → 할 일
        if i["kind"] in ("보류", "할 일") and _OWNER_LATER.search(f"{i.get('quote') or ''} {i['text']}"):
            if i["kind"] == "보류":
                notes.append(f"보류 «{i['text'][:20]}» → 할 일(사람만 정하지 않음)")
            i.update(kind="할 일", owner=NO_OWNER, speaker=None)   # 말한 사람이 담당이 아니다

    for i in list(items):   # 보류이면서 «제가 확인해 볼게요»처럼 스스로 맡은 일 → 보류는 두고 할 일도(10/27 02)
        if i["kind"] != "보류":
            continue
        said = next((ln for ln in transcript.splitlines() if _grounded(i.get("quote") or "", ln)), "")
        if not _COMMIT.search(f"{said} {i.get('quote') or ''}"):
            continue
        title = f"{i['text']} 확인"
        if any(x["kind"] == "할 일" and (_same(x["text"], title) or _same(x["text"], i["text"])) for x in items):
            continue
        notes.append(f"보류 «{i['text'][:20]}»에 스스로 맡은 말이 있어 할 일도 만듦")
        items.append({"kind": "할 일", "text": title, "speaker": i.get("speaker"), "quote": i.get("quote"),
                      "time": i["time"], "grounded": i["grounded"]})

    # 결정 · 보류에 같은 항목이 있으면 결정에서 뺀다
    holds = [i["text"] for i in items if i["kind"] == "보류"]
    kept = []
    for i in items:
        if i["kind"] == "결정" and any(_same(i["text"], h) for h in holds):
            notes.append(f"결정 «{i['text'][:20]}» 뺌(보류에 같은 항목)")
            continue
        kept.append(i)

    def line(i: dict) -> str:
        tail = f" [{i['time']}]" if i["time"] else ""
        check = "" if i["grounded"] else " (확인 필요: 근거가 받아쓴 글에 없음)"
        return f"{i['text']}{tail}{check}"

    # 할 일: 담당 채우기 · 업무별 묶기. 칸과 카드가 같은 목록
    tasks = []
    for i in (x for x in kept if x["kind"] == "할 일"):
        owner = (i.get("owner") or "").strip()
        owner_role = owner if owner in roles else None
        if owner and owner != NO_OWNER and not owner_role and owner not in transcript:
            notes.append(f"할 일 «{i['text'][:20]}» 담당 «{owner}» 지움(회의에서 나오지 않음)")
            owner = ""
        if owner_role:
            owner = f"{owner_role}(추정)"
        sp = speakers.get(i.get("speaker")) if isinstance(i.get("speaker"), int) else None
        if not owner:   # 남에게 시킨 말이면 말한 사람이 담당이 아니다
            asked = _REQUEST.search(f"{i.get('quote') or ''} {i['text']}")
            owner = NO_OWNER if asked else who(i.get("speaker"))
        group = titles.get(owner) or owner_role or (None if owner == NO_OWNER else (sp or {}).get("role")) or NO_OWNER
        due = (i.get("due") or "").strip() or None
        body = "\n".join([f"무엇을: {i['text']}", f"담당: {owner}", f"기한: {due or '확인 필요'}",
                          f"근거: «{i.get('quote') or ''}»" + (f" [{i['time']}]" if i["time"] else "")])
        tasks.append({"title": i["text"], "body": body, "group": group, "owner": owner, "due": due, "line": line(i)})

    out = []
    attend = []
    for n in sorted(speakers):
        sp = speakers[n]
        if sp["name"]:
            attend.append(f"화자 {n} = {sp['name']}" + (f"({sp['role']})" if sp["role"] else ""))
        elif sp["role"]:
            attend.append(f"화자 {n} = {sp['role']}(추정" + (f": {sp['evidence']}" if sp["evidence"] else "") + ")")
        else:
            attend.append(f"화자 {n}(확인 필요)")
    out.append("참석: " + (" · ".join(attend) if attend else "확인 필요"))
    out += ["", "배경"] + ([f"- {b}" for b in raw.get("background") or [] if str(b).strip()] or ["- 없음"])
    for kind in ("결정", "보류"):
        rows = [f"- {line(i)}" for i in kept if i["kind"] == kind]
        out += ["", kind] + (rows or ["- 없음"])
    out += ["", "할 일(업무별)"]
    order = list(dict.fromkeys([t["group"] for t in tasks if t["group"] != NO_OWNER] + [NO_OWNER]))
    rows = [f"- {g}: {t['line']} — {t['owner']}" + (f" · {t['due']}" if t["due"] else "")
            for g in order for t in tasks if t["group"] == g]
    out += rows or ["- 없음"]
    rows = [f"- {line(i)}" for i in kept if i["kind"] == "질문"]
    out += ["", "질문"] + (rows or ["- 없음"])
    for t in tasks:
        t.pop("line")
    return Minutes(str(raw.get("title") or "회의").strip(), "\n".join(out), tasks, notes)
