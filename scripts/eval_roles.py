"""같은 질문을 개발자 · 비개발자로 돌려 노드별 답을 코드로 채점한다(10/27 강사 피드백: 역할별 출력 품질).

    python scripts/eval_roles.py --label luna-x3 --runs 3            질문 세트 전부, 3번씩
    python scripts/eval_roles.py --label try --only P-status-3        하나만
    python scripts/eval_roles.py --label v2 --rescore docs/tests/results/<…>-roles-<label>.json   모델 없이 지금 규칙으로 다시 채점

질문 세트: docs/tests/role-pairs/pairs.yaml. 모델 · 실행 방식은 run_scenarios.py 와 같다(SCENARIO_* 환경 변수, 가짜 GitHub).
결과: docs/tests/results/<날짜-시각>-roles-<label>.json · .md (덮어쓰지 않는다)

채점(답 하나마다)
- 경로: 기대한 의도 · 노드 · 승인 카드
- 조회(lookup: true 인 질문): 성공한 조회 도구가 하나도 없음
- 꼭 들어갈 말(must): 두 직군 모두
- 지어낸 번호 · 날짜 · 사람: 사람 말 · 도구 결과 · 승인 카드에 없는데 답에 나온 것
- 했다는 말: «만들었다 · 남겼다 · 보냈다»고 했는데 성공한 기록 도구가 없음
- 비개발자: 개발 용어(jargon.txt). 진행 보고는 보낼 글(plain)을 비개발자 글로 본다
- 개발자: 조회한 번호가 있는데 답에 번호가 하나도 없음
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAIRS = ROOT / "docs" / "tests" / "role-pairs" / "pairs.yaml"
JARGON = ROOT / "docs" / "tests" / "role-pairs" / "jargon.txt"
RESULTS = ROOT / "docs" / "tests" / "results"
MEMBERS = ("지수", "현우", "서연", "민지", "태호")
ACCOUNTS = {"dev": {"id": "hyunwoo", "name": "현우", "role": "dev", "title": "개발"},
            "non_dev": {"id": "jisoo", "name": "지수", "role": "non_dev", "title": "기획"}}
REF = re.compile(r"#\d+(?!\d)")   # «#10이»처럼 조사가 붙어도 읽는다(한글은 \b 경계가 아니다)
DATE = re.compile(r"\d{1,2}/\d{1,2}|\d{1,2}월\s?\d{1,2}일|[월화수목금토일]요일|내일|모레|다음\s?주|이번\s?주|\d+\s?(?:일|주)\s?(?:안|이내|뒤|후)")
CLAIM = re.compile(r"(?:만들었|남겼|보냈|등록했)(?:어요|습니다|다)")   # 끝맺는 말만(«등록했지만 보류»는 상태 설명)
DONE = re.compile(r"만들었|남겼")
FACT_NODES = ("status", "change", "report", "request", "meeting")   # 사실(번호 · 사람)을 전하는 노드. 일반 대화의 예시 이름은 세지 않는다
PROBLEMS = ("route", "no_lookup", "missing", "invented_refs", "invented_dates", "invented_people", "false_done", "jargon", "dev_refs")


def jargon_words(path: Path = JARGON) -> list[str]:
    return [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")]


def _jargon(text: str, words: list[str]) -> list[str]:
    found = []
    for w in words:
        if w.isascii():   # 영어는 낱말 단위로(«API» 가 «RAPID» 안에서 잡히지 않게)
            hit = re.search(rf"(?<![A-Za-z]){re.escape(w)}(?![A-Za-z])", text, re.I)
        else:
            hit = w in text
        if hit:
            found.append(w)
    return found


def _sources(item: dict, run: dict) -> str:
    parts = list(item.get("turns") or [])
    for r in run.get("tool_results") or []:
        parts.append(r.get("summary") or "")
        table = r.get("table") or {}
        parts += [" ".join(map(str, row)) for row in table.get("rows") or []]
    parts += run.get("cards") or []
    return "\n".join(parts)


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


def score(item: dict, role: str, run: dict, speaker: str, words: list[str] | None = None) -> dict:
    """role: dev · non_dev · report(진행 보고 — 말하는 사람은 개발자, 보낼 글은 비개발자가 읽음)."""
    words = jargon_words() if words is None else words
    reply = run.get("reply") or ""
    calls = list(zip(run.get("tool_args") or [], run.get("tool_results") or []))
    # 사람에게 실제로 간 글: 성공한 호출의 인자만(코드가 돌려보낸 첫 시도는 빼고). 결과 기록이 없으면 인자 전부
    sent = ([a for a, r in calls if isinstance(a, dict) and r.get("ok")] if calls
            else [a for a in run.get("tool_args") or [] if isinstance(a, dict)])
    plain = "\n".join(str(a.get("plain")) for a in sent if a.get("plain"))
    said = "\n".join([reply, plain] + [str(a.get("detail") or "") for a in sent])   # 사람에게 가는 글 전부
    src = _sources(item, run)
    asked = (run.get("trace") or {}).get("result") == "asked"   # 되묻는 글은 코드가 만든다(비슷한 항목 번호 포함)
    exp, tr = item.get("expect") or {}, run.get("trace") or {}

    route = (tr.get("intent") == exp.get("intent") and tr.get("node") == exp.get("node")
             and bool(run.get("approval")) == bool(exp.get("approval")))
    missing = [m for m in item.get("must") or [] if not any(w and w in said for w in str(m).split("|"))]
    src_refs = set(REF.findall(src))
    invented_refs = [] if asked else sorted({r for r in REF.findall(said) if r not in src_refs}, key=said.index)
    flat = _squash(src)
    invented_dates = sorted({d for d in DATE.findall(said) if _squash(d) not in flat}, key=said.index)
    invented_people = ([m for m in MEMBERS if m in said and m not in src and m != speaker]
                       if item.get("node") in FACT_NODES else [])
    done = any(r.get("ok") and DONE.search(r.get("summary") or "") for r in run.get("tool_results") or [])
    false_done = bool(CLAIM.search(reply)) and not done
    if role == "non_dev":   # 비개발자가 질문에 직접 쓴 말(«캐시 무효화가 뭐예요?»)은 빼고 센다
        asked_words = " ".join(item.get("turns") or [])
        jargon = [w for w in _jargon(reply, words) if w not in _jargon(asked_words, words)]
    elif role == "report":
        jargon = _jargon(plain, words)
    else:
        jargon = []
    dev_refs = role != "dev" or not src_refs or bool(REF.search(reply))
    looked = any(r.get("ok") for r in run.get("tool_results") or [])
    no_lookup = bool(item.get("lookup")) and not looked   # 조회해야 하는 질문인데 조회 결과가 하나도 없음

    problems = []
    if not route:
        problems.append(f"경로: 기대 {exp.get('intent')}→{exp.get('node')}(승인 {bool(exp.get('approval'))}) · "
                        f"실제 {tr.get('intent')}→{tr.get('node')}(승인 {bool(run.get('approval'))})")
    if no_lookup:
        problems.append("조회 안 함: 성공한 조회 도구 없음")
    problems += [f"빠짐: «{m}»" for m in missing]
    problems += [f"지어낸 번호: {r}" for r in invented_refs] + [f"지어낸 날짜: {d}" for d in invented_dates]
    problems += [f"지어낸 사람: {p}" for p in invented_people]
    if false_done:
        problems.append("했다고 함: 성공한 기록 도구 없음")
    problems += [f"개발 용어: {w}" for w in jargon]
    if not dev_refs:
        problems.append("개발자 답에 번호 없음")
    return {"id": item["id"], "node": item.get("node"), "role": role, "route": route, "no_lookup": no_lookup, "missing": missing,
            "invented_refs": invented_refs, "invented_dates": invented_dates, "invented_people": invented_people,
            "false_done": false_done, "jargon": jargon, "dev_refs": dev_refs, "problems": problems,
            "passed": not problems, "asked": asked, "reply": reply, "plain": plain, "trace": tr,
            "speaker": speaker, "raw": {k: run.get(k) for k in ("reply", "tool_results", "tool_args", "cards", "approval", "trace")}}


def rescore(item: dict, row: dict, words: list[str] | None = None) -> dict:
    """저장한 결과 한 줄을 지금 채점 규칙으로 다시 채점한다(모델을 다시 부르지 않음)."""
    return {**score(item, row["role"], row["raw"], row["speaker"], words), "run": row.get("run")}


def summarize(rows: list[dict]) -> dict[tuple[str, str], dict]:
    """(노드, 직군)마다: 답 수 · 합격 수 · 문제별로 그 문제가 나온 답의 수."""
    out: dict[tuple[str, str], dict] = {}
    for r in rows:
        b = out.setdefault((r["node"], r["role"]), {"runs": 0, "passed": 0, **{p: 0 for p in PROBLEMS}})
        b["runs"] += 1
        b["passed"] += int(r["passed"])
        b["route"] += int(not r["route"])
        b["dev_refs"] += int(not r["dev_refs"])
        b["false_done"] += int(r["false_done"])
        b["no_lookup"] += int(r["no_lookup"])
        for p in ("missing", "invented_refs", "invented_dates", "invented_people", "jargon"):
            b[p] += int(bool(r[p]))
    return out


LABELS = {"route": "경로 틀림", "no_lookup": "조회 안 함", "missing": "빠짐", "invented_refs": "지어낸 번호", "invented_dates": "지어낸 날짜",
          "invented_people": "지어낸 사람", "false_done": "안 한 일을 했다고 함", "jargon": "개발 용어(비개발자)",
          "dev_refs": "번호 없음(개발자)"}
ROLE_NAMES = {"dev": "개발자", "non_dev": "비개발자", "report": "보고(비개발자가 읽음)"}


def write_results(label: str, rows: list[dict], meta: dict, folder: Path = RESULTS) -> dict[str, Path]:
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
    base = folder / f"{stamp}-roles-{label}"
    table = summarize(rows)
    data = {"meta": {**meta, "label": label, "at": stamp},
            "summary": {f"{n}/{r}": v for (n, r), v in table.items()}, "rows": rows}
    base.with_suffix(".json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    total = sum(r["passed"] for r in rows)
    lines = [f"# 직군별 답 품질 — {label}", "",
             f"시각 {stamp} · 모델 {meta.get('model', '?')} · 실행 {meta.get('runs', '?')}번 · 합격 {total} / {len(rows)}", "",
             "칸의 숫자는 그 문제가 나온 답의 수다.", "",
             "| 노드 | 직군 | 답 | 합격 | " + " | ".join(LABELS.values()) + " |",
             "|---|---|---|---|" + "---|" * len(LABELS)]
    for (node, role), b in sorted(table.items()):
        lines.append(f"| {node} | {ROLE_NAMES.get(role, role)} | {b['runs']} | {b['passed']} | "
                     + " | ".join(str(b[p]) for p in LABELS) + " |")
    lines += ["", "## 같은 질문, 두 직군의 답(첫 번째 실행)", ""]
    first: dict[str, dict[str, dict]] = {}
    for r in rows:
        first.setdefault(r["id"], {}).setdefault(r["role"], r)
    for sid, by_role in first.items():
        lines += [f"### {sid}", ""]
        for role, r in by_role.items():
            shown = r["plain"] if role == "report" and r["plain"] else r["reply"]
            lines += [f"**{ROLE_NAMES.get(role, role)}** — {'합격' if r['passed'] else '; '.join(r['problems'])}", "",
                      "> " + (shown or "(글 없음)").replace("\n", "\n> "), ""]
    lines += ["## 문제가 나온 답 전부", ""]
    for r in rows:
        if r["problems"]:
            lines.append(f"- {r['id']} · {ROLE_NAMES.get(r['role'], r['role'])} (실행 {r.get('run', '?')}): {'; '.join(r['problems'])}")
    md = base.with_suffix(".md")
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"json": base.with_suffix(".json"), "md": md}


def load(path: Path = PAIRS) -> list[dict]:
    import yaml

    return yaml.safe_load(path.read_text(encoding="utf-8"))


def roles_of(item: dict) -> list[str]:
    return ["report"] if item.get("node") == "report" else ["dev", "non_dev"]


def scenario_for(item: dict, role: str) -> dict:
    """run_scenarios.run_one 이 받는 시나리오 모양으로. 진행 보고는 개발자가 말한다."""
    account = ACCOUNTS["dev" if role == "report" else role]
    return {"id": f"{item['id']}-{role}", "account": account, "situation": item.get("situation", "status"),
            "channel": item.get("channel", "진행"), "turns": item["turns"], "tracker": item.get("tracker"),
            "expect": item.get("expect") or {}}


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--only", default="")
    ap.add_argument("--rescore", default="", help="저장한 결과 json 을 모델 없이 지금 규칙으로 다시 채점한다")
    a = ap.parse_args(argv)
    if a.rescore:
        old = json.loads(Path(a.rescore).read_text(encoding="utf-8"))
        items = {i["id"]: i for i in load()}
        rows = [rescore(items[r["id"]], r) for r in old["rows"]]
        paths = write_results(a.label, rows, {**old["meta"], "rescored_from": Path(a.rescore).name})
        print(f"합격 {sum(r['passed'] for r in rows)} / {len(rows)} · {paths['md']}")
        return 0
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import run_scenarios as rs

    sys.path.insert(0, str(rs.HOST))
    from agent_host.llm import OpenAILLM

    base = os.environ.get("SCENARIO_BASE_URL") or os.environ.get("OPENAI_BASE_URL") or None
    key = os.environ.get("SCENARIO_API_KEY") or os.environ.get("OPENAI_API_KEY")
    model = os.environ.get("SCENARIO_MODEL") or os.environ.get("OPENAI_MODEL")
    effort = os.environ.get("SCENARIO_REASONING_EFFORT") or os.environ.get("OPENAI_REASONING_EFFORT") or None
    if not key or not model:
        print("SCENARIO_API_KEY · SCENARIO_MODEL(또는 OPENAI_*)를 넣어 주세요")
        return 2
    only = {x for x in a.only.split(",") if x}
    items = [i for i in load() if not only or i["id"] in only]
    words = jargon_words()
    rows = []
    for n in range(1, a.runs + 1):
        for item in items:
            for role in roles_of(item):
                sc = scenario_for(item, role)
                run = rs.run_one(sc, OpenAILLM(key, model, base, effort), "nodes")
                r = {**score(item, role, run, sc["account"]["name"], words), "run": n}
                rows.append(r)
                print(f"{n} {'합격' if r['passed'] else '문제'} {item['id']} {role} {'; '.join(r['problems'])}", flush=True)
    paths = write_results(a.label, rows, {"model": model, "base_url": base or "openai", "reasoning_effort": effort,
                                          "runs": a.runs})
    print(f"합격 {sum(r['passed'] for r in rows)} / {len(rows)} · {paths['md']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
