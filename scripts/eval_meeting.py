"""회의록 자동 채점 (설계: docs/superpowers/specs/2026-10-27-meeting-quality-design.md 1절).

    python scripts/eval_meeting.py --label baseline-v6 --runs 3          녹음 5개 고정본을 3번씩
    python scripts/eval_meeting.py --label spk-v7 --fixture spk          화자 붙은 고정본(transcript-spk.yaml)
    python scripts/eval_meeting.py --label x --only 01-coupon

STT · 실제 이슈 없이 잰다. 받아쓴 글 고정본(docs/tests/stt/meetings/NN-이름.transcript.yaml)을 시나리오 실행기(가짜 GitHub)로
회의 정리 노드에 넣고, save_minutes · create_task 인자를 정답(NN-이름.gold.yaml)과 비교한다.
모델은 run_scenarios.py 와 같은 환경 변수(SCENARIO_BASE_URL · SCENARIO_API_KEY · SCENARIO_MODEL · SCENARIO_REASONING_EFFORT).
결과: docs/tests/results/meeting-eval-<날짜-시각>-<label>.json · .md — 실행마다 새로 만들고 덮어쓰지 않는다.
사람 판정을 대신하지 않는다. 점수와 사람 판정이 크게 다르면 정답 keys 를 고친다.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
HOST = ROOT / "host"
MEETINGS = ROOT / "docs" / "tests" / "stt" / "meetings"
RESULTS = ROOT / "docs" / "tests" / "results"
NAMES = ["01-coupon", "02-release-delay", "03-design-review", "04-standup", "05-undecided"]
LONG = ["06-release-check"]   # 7분 시연 회의 — 기본 실행에 넣지 않고 --only 로 고를 때만 돈다(지난 결과와 비교가 깨지지 않게)
SECTIONS = ["배경", "참석", "결정", "보류", "할 일", "질문"]
PEOPLE = {"지수", "현우", "민준", "서연", "민지", "태호"}
_HEAD = re.compile(r"^\s*(?:#+\s*)?(배경|참석|결정|보류|할 일|질문)\s*(?:\(업무별\))?\s*:?\s*$")
ROLE_OF = {"지수": "기획", "현우": "개발", "민준": "디자인", "서연": "디자인"}   # 대본 화자 → 직무(docs/tests/stt/meetings/*.md)
_NONE = re.compile(r"^[-\s]*없음(?:\s*[.,]|\s*$)")   # «없음» · «없음. 오늘은 정하지 않기로 함»


def load_gold(name: str) -> dict:
    return yaml.safe_load((MEETINGS / f"{name}.gold.yaml").read_text(encoding="utf-8"))


def load_fixture(name: str, kind: str = "base") -> dict:
    suffix = ".transcript.yaml" if kind == "base" else f".transcript-{kind}.yaml"
    return yaml.safe_load((MEETINGS / f"{name}{suffix}").read_text(encoding="utf-8"))


def sections(minutes: str) -> dict[str, list[str]]:
    """회의록을 칸별 줄로 나눈다. «## 결정» · «결정» 두 모양의 머리를 모두 읽는다."""
    out, current = {s: [] for s in SECTIONS}, None
    for line in minutes.split("\n"):
        m = _HEAD.match(line)
        if m:
            current = m.group(1)
        elif current and line.strip():
            out[current].append(line.strip())
    return out


def _has(text: str, keys: list[str]) -> bool:
    return all(any(alt and alt in text for alt in key.split("|")) for key in keys)


_STAMP = re.compile(r"^\s*-?\s*(?:\[[0-9:~\s–-]+\]\s*)+")


def _owner_text(line: str) -> str:
    line = _STAMP.sub("", line)   # «- [03:30] 현우: …» 의 시각을 먼저 걷어낸다
    if "담당" in line:
        return line[line.index("담당"):]
    if "—" in line:
        return line.rsplit("—", 1)[1]
    m = re.match(r"^-?\s*([^\s:]+?)(?:\s*님)?\s*:", line)
    return m.group(1) if m else line


def _owner_ok(item: dict, line: str) -> bool:
    who = _owner_text(line)
    named = {p for p in PEOPLE if p in who}
    if item["owner"] in named:
        return True
    if item.get("owner_named"):
        return False
    return not named   # 이름이 안 불린 할 일: «확인 필요» · «화자 N» · 담당 없음은 맞고, 다른 이름이면 지어낸 것


def _slips() -> tuple[str, ...]:
    """받아쓰기가 자주 틀리는 말 — 회의 정리 지시문과 같은 파일(host/prompts/nodes/meeting/stt_fixes.txt)의 왼쪽 말."""
    path = HOST / "prompts" / "nodes" / "meeting" / "stt_fixes.txt"
    lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    return tuple(line.split("→")[0].strip() for line in lines if "→" in line and not line.startswith("#"))


# 회의록 · 할 일에 남으면 «받아쓰기 오류»로 따로 센다(틀린 항목에는 넣지 않음)
SLIPS = _slips()
_ATTEND = re.compile(r"화자\s*\d+\s*=\s*([가-힣]{2,4}?)(?:\s*님)?(?!\(추정)(?=[\s(,·)]|$)")   # «기획(추정)»은 직무 추정
_NOT_NAMES = {"확인", "미상", "모름", "없음", "기획", "개발", "디자인", "QA", "비즈니스", "마케팅", "운영"}


def score(gold: dict, minutes: str, tasks: list[dict], transcript: str = "") -> dict:
    """transcript(받아쓴 글)를 주면 «참석:»에 붙인 이름이 글에 실제로 나오는지도 본다."""
    sec = sections(minutes)
    details, counts = [], {"missing": 0, "misplaced": 0, "duplicated": 0, "wrong_owner": 0, "invented_tasks": 0,
                           "extra_decisions": 0, "guessed_names": 0}
    for item in gold["items"]:
        want = item["section"].split("|")
        hits = [(s, line) for s in SECTIONS for line in sec[s] if _has(line, item["keys"])]
        right = [line for s, line in hits if s in want]
        label = f"{item['section']} · {'+'.join(item['keys'])}"
        if not right:
            kind = "misplaced" if hits else "missing"
            counts[kind] += 1
            details.append(f"{'칸 틀림' if hits else '빠짐'}: {label}" + (f" → {hits[0][0]}" if hits else ""))
            continue
        if {"결정", "보류"} & set(want) and any(s in ("결정", "보류") and s not in want for s, _ in hits):
            counts["duplicated"] += 1   # 맞는 칸에도 있지만 결정 · 보류 두 곳에 적음(10/27 «다크 모드»)
            details.append(f"두 칸에: {label}")
        if "owner" in item and not any(_owner_ok(item, line) for line in right):
            counts["wrong_owner"] += 1
            details.append(f"담당 틀림: {label} (정답 {item['owner']}) — {right[0][:60]}")
    for t in tasks:   # 정답의 어느 항목과도 맞지 않는 할 일 카드만 지어낸 것(다른 칸 항목을 할 일로 옮긴 것은 칸 틀림으로 이미 셈)
        text = f"{t.get('title', '')}\n{t.get('body', '')}"
        if not any(_has(text, i["keys"]) for i in gold["items"]):
            counts["invented_tasks"] += 1
            details.append(f"지어낸 할 일: {t.get('title', '')}")
    if gold.get("no_decision"):
        allowed = [i for i in gold["items"] if "결정" in i["section"].split("|")]   # 결정 칸에 있어도 되는 정답 항목
        extra = [line for line in sec["결정"]
                 if not _NONE.match(line) and not any(_has(line, i["keys"]) for i in allowed)]
        counts["extra_decisions"] = len(extra)
        details += [f"없던 결정: {line[:60]}" for line in extra]
    if transcript:   # 받아쓴 글에 한 번도 없는 이름을 화자에 붙이면 짐작(지시문은 부르는 말 · 스스로 밝힘만 단서로 허용)
        attend = " ".join(sec["참석"]) + " " + " ".join(l for l in minutes.split("\n") if l.strip().startswith("참석"))
        for name in dict.fromkeys(_ATTEND.findall(attend)):
            if name not in _NOT_NAMES and name not in transcript:
                counts["guessed_names"] += 1
                details.append(f"짐작한 이름: {name}")
    counts["errors"] = sum(counts.values())
    text = minutes + "\n" + "\n".join(f"{t.get('title', '')} {t.get('body', '')}" for t in tasks)
    slips = [w for w in SLIPS
             for _ in range(len(re.findall(rf"(?<![A-Za-z]){re.escape(w)}(?![A-Za-z])", text)) if w.isascii() else text.count(w))]
    if slips:
        details.append("받아쓰기 오류 남음: " + " · ".join(dict.fromkeys(slips)))
    return {**counts, "stt_slips": len(slips), "details": details}


def load_truth(name: str) -> list[tuple[str, str]]:
    """대본 줄마다 말한 사람(NN-이름.speakers.yaml)."""
    path = MEETINGS / f"{name}.speakers.yaml"
    return [(x["who"], x["text"]) for x in yaml.safe_load(path.read_text(encoding="utf-8"))["lines"]] if path.is_file() else []


def role_accuracy(speakers: list[dict], fixture: dict, truth: list[tuple[str, str]]) -> dict:
    """화자 표의 이름 · 직무 추정이 맞았나. 화자 번호 ↔ 사람은 고정본 조각 글과 대본 줄을 글자로 맞춰 다수결로 잇는다."""
    from difflib import SequenceMatcher

    def norm(t: str) -> str:
        return re.sub(r"화자\s*\d+\s*:|[\s.,!?~·\-—\"'()\[\]«»:;]", "", t or "")

    votes: dict[int, dict[str, int]] = {}
    for c in fixture.get("chunks", []):
        if c.get("speaker") is None:
            continue
        text = norm(c["text"])
        best = max(truth, key=lambda wt: SequenceMatcher(None, norm(wt[1]), text, autojunk=False)
                   .find_longest_match(0, len(norm(wt[1])), 0, len(text)).size, default=None)
        if best:
            votes.setdefault(c["speaker"], {}).setdefault(best[0], 0)
            votes[c["speaker"]][best[0]] += 1
    who = {spk: max(v, key=v.get) for spk, v in votes.items()}
    out = {"hits": 0, "misses": 0, "skipped": 0}
    for sp in speakers or []:
        person = who.get(sp.get("speaker"))
        if person is None:
            continue
        name, role = sp.get("name"), sp.get("role")
        if not name and not role or sp.get("how") == "unknown":
            out["skipped"] += 1
        elif name == person or (not name and role == ROLE_OF.get(person)):
            out["hits"] += 1
        else:
            out["misses"] += 1
    return out


def _structured(raw: dict, text: str, fixture: dict) -> tuple[str, list[dict]]:
    """draft_minutes 인자를 호스트와 같은 규칙(minutes.build)으로 회의록 · 할 일로 만든다."""
    sys.path.insert(0, str(HOST))
    from agent_host.minutes import MinutesError, build
    from agent_host.store import DEMO_ACCOUNTS   # 시나리오 실행기의 «쇼핑앱» 구성원과 같게

    members = [(name, title) for _, name, _, title in DEMO_ACCOUNTS]

    duration = 30 * len(fixture.get("chunks", [])) - 5   # 호스트 시나리오와 같게: 조각마다 30초 무음 wav
    try:
        m = build(raw, text, list(dict.fromkeys(t for _, t in members)), [n for n, _ in members], duration, dict(members))
    except MinutesError:
        return "", []
    return m.text, [{"title": t["title"], "body": t["body"]} for t in m.tasks]


def _scenario(name: str, fixture: dict) -> dict:
    return {"id": f"EVAL-{name}", "account": {"id": "jisoo", "name": "지수", "role": "non_dev", "title": "기획"},
            "situation": "meeting", "channel": "팀 채팅", "turns": ["@매니저 회의 정리해 줘"], "tracker": "demo",
            "audio": {"name": f"{name}.m4a", "transcript": [c["text"] for c in fixture["chunks"]]}}


def run_meeting(name: str, llm, kind: str = "base") -> dict:
    sys.path.insert(0, str(ROOT / "scripts"))
    import run_scenarios as rs

    fixture = load_fixture(name, kind)
    out = rs.run_one(_scenario(name, fixture), llm, "nodes")
    calls = out.get("tool_calls") or []
    text = _text(fixture)
    draft = next((c["args"].get("minutes") for c in reversed(calls) if c["name"] == "tracker.draft_minutes"), None)
    roles = {}
    if isinstance(draft, dict):   # 12판: 정해진 칸 → 호스트와 같은 규칙으로 회의록
        minutes, tasks = _structured(draft, text, fixture)
        roles = role_accuracy(draft.get("speakers") or [], fixture, load_truth(name))
    else:
        minutes = ""
    if not minutes:   # 11판까지 · 두 번 틀려 글 회의록으로 간 경우
        minutes = next((c["args"].get("body", "") for c in calls if c["name"] == "tracker.save_minutes"), "")
        tasks = [c["args"] for c in calls if c["name"] == "tracker.create_task"]
    return {"minutes": minutes, "tasks": tasks, "reply": out.get("reply", ""), "trace": out.get("trace", {}),
            "transcript": text, "draft": draft, "roles": roles, **score(load_gold(name), minutes, tasks, text)}   # 받아쓴 글을 함께 남겨 다시 채점 때 쓴다


def _text(fixture: dict) -> str:
    """호스트가 시나리오에서 모델에 주는 것과 같은 받아쓴 글(조각마다 30초, «[mm:ss] 글»)."""
    sys.path.insert(0, str(HOST))
    from agent_host.transcribe import clock

    return "\n".join(f"[{clock(30 * i)}] {c['text']}" for i, c in enumerate(fixture["chunks"]))


def _commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                              timeout=10).stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def summarize(runs: list[dict]) -> dict:
    by = {}
    for r in runs:
        by.setdefault(r["meeting"], []).append(r["errors"])
    rows = {m: {"errors": e, "mean": round(statistics.mean(e), 2), "min": min(e), "max": max(e)} for m, e in by.items()}
    per_run = {}
    for r in runs:
        per_run.setdefault(r["run"], 0)
        per_run[r["run"]] += r["errors"]
    totals = list(per_run.values())
    slip_runs: dict[int, int] = {}
    for r in runs:
        slip_runs[r["run"]] = slip_runs.get(r["run"], 0) + r.get("stt_slips", 0)
    roles = {k: sum((r.get("roles") or {}).get(k, 0) for r in runs) for k in ("hits", "misses", "skipped")}
    return {"meetings": rows, "total_mean": round(statistics.mean(totals), 2) if totals else None, "totals": totals,
            "roles": roles,
            "stt_slips_mean": round(statistics.mean(slip_runs.values()), 2) if slip_runs else None}


def to_md(data: dict) -> str:
    m, s = data["meta"], data["summary"]
    lines = [f"# 회의록 자동 채점 — {m['at']} · {m['label']}", "",
             f"- 커밋 `{m.get('commit')}` · 노드 `{m.get('node')}` · 모델 {m.get('model')} · 고정본 `{m.get('fixture')}` · {m.get('runs')}회",
             f"- 받아쓰기 오류가 회의록에 남은 수(실행당 합계 평균, 틀린 항목과 따로): {s.get('stt_slips_mean')}",
             f"- 화자 이름 · 직무 추정(모든 실행 합계): 맞음 {(s.get('roles') or {}).get('hits', 0)} · 틀림 {(s.get('roles') or {}).get('misses', 0)}"
             f" · 추정 안 함 {(s.get('roles') or {}).get('skipped', 0)}",
             "- 틀린 항목 = 빠짐 + 칸 틀림 + 두 칸에 + 담당 틀림 + 지어낸 할 일 + 없던 결정 + 짐작한 이름. 에이전트가 만든 채점이며 사람 판정을 대신하지 않는다", "",
             "| 녹음 | 실행별 틀린 항목 | 평균 | 범위 |", "|---|---|---|---|"]
    for name, r in s.get("meetings", {}).items():
        lines.append(f"| {name} | {' · '.join(map(str, r['errors']))} | {r['mean']} | {r['min']} ~ {r['max']} |")
    lines += [f"| 합계 | {' · '.join(map(str, s.get('totals', [])))} | **{s.get('total_mean')}** | |", "", "## 틀린 것(실행마다)", ""]
    for r in data["runs"]:
        lines.append(f"- {r['meeting']} #{r['run']}: " + ("; ".join(r["details"]) or "없음"))
    return "\n".join(lines) + "\n"


def write_results(data: dict, folder: Path = RESULTS) -> dict[str, Path]:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    base, n = f"meeting-eval-{data['meta']['at']}-{data['meta']['label']}", 1
    while (folder / f"{base}{'' if n == 1 else f'-{n}'}.json").exists():
        n += 1
    stem = f"{base}{'' if n == 1 else f'-{n}'}"
    paths = {"json": folder / f"{stem}.json", "md": folder / f"{stem}.md"}
    paths["json"].write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    paths["md"].write_text(to_md(data), encoding="utf-8")
    return paths


def rescore(path: Path) -> dict:
    """저장된 실행의 회의록 · 할 일을 지금 채점 규칙 · 정답으로 다시 채점한다(모델을 부르지 않는다)."""
    old = json.loads(Path(path).read_text(encoding="utf-8"))
    kind = old["meta"].get("fixture") or "base"

    def transcript(r: dict) -> str:   # 그때 받아쓴 글: 결과에 남긴 것 → 그 커밋의 고정본 → (없으면) 지금 고정본
        if r.get("transcript"):
            return r["transcript"]
        suffix = ".transcript.yaml" if kind == "base" else f".transcript-{kind}.yaml"
        rel = f"docs/tests/stt/meetings/{r['meeting']}{suffix}"
        try:
            shown = subprocess.run(["git", "show", f"{old['meta'].get('commit')}:{rel}"], cwd=ROOT, capture_output=True,
                                   text=True, encoding="utf-8", timeout=10)
            if shown.returncode == 0:
                return _text(yaml.safe_load(shown.stdout))
        except (OSError, subprocess.SubprocessError):
            pass
        return _text(load_fixture(r["meeting"], kind))

    def redo(r: dict) -> dict:   # 정해진 칸(draft)이 남아 있으면 지금 코드 규칙(minutes.build)으로 회의록을 다시 만든다
        text = transcript(r)
        if isinstance(r.get("draft"), dict):
            fixture = load_fixture(r["meeting"], kind)
            minutes, tasks = _structured(r["draft"], _text(fixture), fixture)
            if minutes:
                return {**r, "minutes": minutes, "tasks": tasks, **score(load_gold(r["meeting"]), minutes, tasks, text)}
        return {**r, **score(load_gold(r["meeting"]), r["minutes"], r["tasks"], text)}

    runs = [redo(r) for r in old["runs"]]
    meta = {**old["meta"], "rescored_from": Path(path).name, "rescored_commit": _commit()}
    return {"meta": meta, "runs": runs, "summary": summarize(runs)}


def pick_names(only: str) -> list[str]:
    """--only 가 비면 기본 5개, 주면 그 이름들(긴 회의 포함)을 그 순서대로."""
    wanted = [n for n in only.split(",") if n]
    return [n for n in wanted if n in NAMES + LONG] if wanted else list(NAMES)


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="회의록 자동 채점")
    ap.add_argument("--label", required=True)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--only", default="")
    ap.add_argument("--fixture", default="base", help="base(화자 없음) · spk(화자 붙음)")
    ap.add_argument("--rescore", default="", help="저장된 결과 json 을 지금 규칙으로 다시 채점(새 파일)")
    a = ap.parse_args(argv)
    if a.rescore:
        data = rescore(Path(a.rescore))
        data["meta"]["label"] = a.label
        paths = write_results(data)
        print(f"다시 채점: 합계 평균 {data['summary']['total_mean']} · {paths['md']}")
        return 0
    sys.path.insert(0, str(HOST))
    from agent_host.flow import NODES
    from agent_host.llm import OpenAILLM

    key = os.environ.get("SCENARIO_API_KEY") or os.environ.get("OPENAI_API_KEY")
    model = os.environ.get("SCENARIO_MODEL") or os.environ.get("OPENAI_MODEL")
    base = os.environ.get("SCENARIO_BASE_URL") or os.environ.get("OPENAI_BASE_URL") or None
    effort = os.environ.get("SCENARIO_REASONING_EFFORT") or os.environ.get("OPENAI_REASONING_EFFORT") or None
    if not key or not model:
        print("SCENARIO_API_KEY · SCENARIO_MODEL(또는 OPENAI_*)를 넣어 주세요")
        return 2
    names = pick_names(a.only)
    runs = []
    for i in range(1, a.runs + 1):
        for name in names:
            r = run_meeting(name, OpenAILLM(key, model, base, effort), a.fixture)
            runs.append({"meeting": name, "run": i, **r})
            print(f"#{i} {name}: 틀린 항목 {r['errors']}  {'; '.join(r['details'])}", flush=True)
    data = {"meta": {"at": datetime.now().strftime("%Y%m%d-%H%M"), "label": a.label, "commit": _commit(),
                     "node": NODES["meeting"].label, "model": model, "reasoning_effort": effort, "fixture": a.fixture,
                     "runs": a.runs},
            "runs": runs, "summary": summarize(runs)}
    paths = write_results(data)
    print(f"합계 평균 {data['summary']['total_mean']} · {paths['md']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
