"""실행 보고서: 기록을 읽어 숫자를 코드로 계산하고 글로 옮긴다. 모델의 말을 숫자로 쓰지 않는다.

보고서를 못 써도 실행의 끝 상태는 바뀌지 않는다.
"""

from __future__ import annotations

import html
import json
import re
from datetime import datetime
from pathlib import Path

STATUS_WORDS = {"done": "완료", "gave_up": "포기", "needs_info": "정보 부족", "submit_failed": "제출 실패", "unsafe": "안전 검사 실패", "unknown": "알 수 없음"}
SUMMARY_IN_REPORT = 300
TOKEN_NAMES = {"input": "input_tokens", "output": "output_tokens", "cache_read": "cache_read_tokens", "cache_write": "cache_write_tokens"}


def _rows(path: Path) -> tuple[list[dict], int]:
    """(읽은 줄, 깨진 줄 수). 파일이 없으면 빈 목록이다."""
    if not path.exists():
        return [], 0
    rows, broken = [], 0
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            row = json.loads(line)
            rows.append(row) if isinstance(row, dict) else None
        except ValueError:
            broken += 1
    return rows, broken


def _seconds(start, end) -> int | None:
    try:
        return round((datetime.fromisoformat(end) - datetime.fromisoformat(start)).total_seconds())
    except (TypeError, ValueError):
        return None


def _mine(rows: list[dict], run_id) -> list[dict]:
    """이 실행의 줄. 이어 간 작업에는 앞선 실행의 줄이 섞여 있다. 번호 없는 옛 줄은 이 실행 것으로 본다."""
    return [r for r in rows if r.get("run_id") in (None, run_id)]


def _issue(number: str, job: str, home: Path, roles: dict, kinds: dict, run_id=None) -> tuple[dict, int]:
    folder = home / job
    if not folder.exists():
        return {"number": int(number), "job": job, "status": "unknown", "attempts": 0, "calls": 0, "turns": 0, "sec": None, "tokens": None, "problems": 0}, 1
    calls, a = _rows(folder / "calls.jsonl")
    progress, b = _rows(folder / "progress.jsonl")
    problems, c = _rows(folder / "problems.jsonl")
    problems = [p for p in problems if "kind" in p]
    calls = _mine(calls, run_id)
    worked = [r for r in _mine(progress, run_id) if r.get("step") != "decision"]    # 사람이 결정하기까지 기다린 시간은 작업 시간이 아니다
    has_tokens = any(x.get("input_tokens") is not None for x in calls)
    tokens = {mine: sum(x.get(theirs) or 0 for x in calls) for mine, theirs in TOKEN_NAMES.items()} if has_tokens else None
    for x in calls:
        role = roles.setdefault(f"{x.get('step')} · {x.get('requested')}", {"calls": 0, "sec": 0, "tokens": 0})
        role["calls"] += 1
        role["sec"] += x.get("sec") or 0
        role["tokens"] += (x.get("input_tokens") or 0) + (x.get("output_tokens") or 0)
    judged = sum(p["kind"] in ("qa_code", "qa_test") for p in problems)
    unjudged = max(0, sum(p["kind"] == "qa_unknown" for p in problems) - judged)   # 판정이 붙은 QA 실패는 판정 쪽으로 한 번만 센다
    for p in problems:
        if p["kind"] != "qa_unknown":
            kinds[p["kind"]] = kinds.get(p["kind"], 0) + 1
    if unjudged:
        kinds["qa_unknown"] = kinds.get("qa_unknown", 0) + unjudged
    submits = [r.get("note") for r in progress if r.get("step") == "submit"]
    return {"number": int(number), "job": job, "status": (submits[-1] if submits else "unknown"), "attempts": max((r.get("attempt") or 0 for r in progress), default=0),
            "calls": len(calls), "turns": sum(x.get("turns") or 0 for x in calls),
            "sec": _seconds(worked[0].get("at"), worked[-1].get("at")) if worked else None, "tokens": tokens, "problems": len(problems) - sum(p["kind"] == "qa_unknown" for p in problems) + unjudged}, a + b + c


def build_metrics(run_dir: Path, home: Path) -> dict:
    run_dir, home = Path(run_dir), Path(home)
    run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
    events, missing = _rows(run_dir / "events.jsonl")
    missing += run.get("failures") or 0
    roles: dict = {}
    kinds: dict = {}
    issues = []
    for number, job in sorted((run.get("jobs") or {}).items(), key=lambda kv: int(kv[0])):
        row, bad = _issue(number, job, home, roles, kinds, run.get("id"))
        issues.append(row)
        missing += bad
    prompts: dict = {}
    parts: list = []
    cost = 0.0
    cut = 0
    for row in issues:
        rows, _ = _rows(home / row["job"] / "calls.jsonl")
        for x in _mine(rows, run.get("id")):
            cost += x.get("cost_usd") or 0
            if x.get("prompt_template"):
                key = f"{x['prompt_template']}@{x.get('prompt_version')}"
                p = prompts.setdefault(key, {"calls": 0, "chars": 0, "tokens": 0, "sec": 0})
                p["calls"] += 1
                p["chars"] += x.get("prompt_chars") or 0
                p["tokens"] += (x.get("input_tokens") or 0) + (x.get("output_tokens") or 0)
                p["sec"] += x.get("sec") or 0
            for part in x.get("prompt_parts") or []:
                cut += "cut_from" in part
                if part.get("kind") == "data":
                    parts.append({"issue": row["number"], "step": x.get("step"), "part": part.get("part"), "chars": part.get("chars", 0)})
    prompts = {k: {"calls": v["calls"], "avg_chars": round(v["chars"] / v["calls"]), "tokens": v["tokens"], "avg_sec": round(v["sec"] / v["calls"])} for k, v in prompts.items()}
    for role in roles.values():
        role["sec"] = round(role["sec"])
        role["avg_sec"] = round(role["sec"] / role["calls"])
    counts: dict = {}
    for row in issues:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
    return {"id": run.get("id"), "repo": run.get("repo"), "status": run.get("status"), "started_at": run.get("started_at"), "sec": _seconds(run.get("started_at"), run.get("ended_at")),
            "issues": issues, "counts": counts, "first_try": sum(r["status"] == "done" and r["attempts"] == 1 for r in issues),
            "prompts": prompts, "largest_parts": sorted(parts, key=lambda x: -x["chars"])[:5], "cut_parts": cut, "cost_usd": round(cost, 4),
            "roles": roles, "problems": kinds, "limit_waits": sum(e.get("kind") == "limit_wait" for e in events), "missing": missing}


def _minutes(sec) -> str:
    return "기록 없음" if sec is None else f"{sec // 60}분 {sec % 60}초"


def _tokens(tokens) -> str:
    return "기록 없음" if tokens is None else f"입력 {tokens['input']:,} · 출력 {tokens['output']:,} · 캐시 읽기 {tokens['cache_read']:,}"


def _cell(value) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def _one_line(text: str) -> str:
    return " ".join(str(text).split())[:SUMMARY_IN_REPORT]


def _optional(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _integration_lines(run: dict, run_dir: Path) -> list[str]:
    found = run.get("integration")
    if not isinstance(found, dict):
        return []
    lines = ["", "## 통합 브랜치", "", f"- 브랜치 `{found.get('branch')}`", f"- 초안 PR: {found.get('pr') or '열지 않음'}"]
    if found.get("main_conflict"):
        lines.append("- 도중에 바뀐 main 과 충돌해 합치지 않았다. 사람이 풀어야 한다")
    lines += [f"- 최종 시험: {_one_line(x)}" for x in found.get("final_failed") or []]
    if found.get("review"):
        lines.append(f"- 통합 리뷰: {_one_line(found['review'])}")
    if found.get("error"):
        lines.append(f"- {_one_line(found['error'])}")
    for row in found.get("rows") or []:
        sha = row.get("sha", "")
        lines.append(f"- #{row.get('number')} 합침: [이 이슈의 변경](https://github.com/{run.get('repo')}/compare/{sha}%5E...{sha})")
    events, _ = _rows(run_dir / "events.jsonl")
    lines += [f"- #{e.get('issue')} 건너뜀: {_one_line(e.get('note') or '')}" for e in events if e.get("kind") == "job_skipped"]
    return lines


def render_report(run: dict, m: dict, home: Path) -> str:
    home = Path(home)
    words = " · ".join(f"{STATUS_WORDS.get(k, k)} {v}" for k, v in m["counts"].items()) or "처리한 이슈 없음"
    lines = [f"# 자동화 실행 보고서 {m.get('id') or run.get('id')}", "", f"저장소 `{m.get('repo')}` · 상태 {m.get('status')}", "", "## 결론", "",
             f"{words}. 첫 시도 통과 {m['first_try']}개. 실행 시간 {_minutes(m['sec'])}. 사용 한도 대기 {m['limit_waits']}회."]
    if m["missing"]:
        lines += ["", f"기록 일부 없음: 읽지 못한 줄이나 작업 폴더가 {m['missing']}건 있다. 아래 숫자는 읽은 기록만 센 값이다."]
    lines.append("")
    run_dir = home / "runs" / str(run.get("id"))
    brief, plan = _optional(run_dir / "brief.json"), _optional(run_dir / "plan.json")
    if brief or plan:
        lines += ["## 요청과 승인한 계획", ""]
        lines += [f"- **{k}:** {_one_line(v)}" for k, v in (brief or {}).items() if v]
        if plan and plan.get("understood"):
            lines.append(f"- **이해한 내용:** {_one_line(plan['understood'])}")
        lines.append("")
    lines += ["## 이슈별 결과", "", "| 이슈 | 작업 | 결과 | 시도 | 호출 | 턴 | 시간 | 토큰 | 문제 |", "|---|---|---|---|---|---|---|---|---|"]
    lines += [f"| #{r['number']} | {_cell(r['job'])} | {STATUS_WORDS.get(r['status'], r['status'])} | {r['attempts']} | {r['calls']} | {r['turns']} | {_minutes(r['sec'])} | {_tokens(r['tokens'])} | {r['problems']} |" for r in m["issues"]]
    lines += _integration_lines(run, run_dir)
    lines += ["", "## 문제와 원인", ""]
    if m["problems"]:
        lines.append("종류별: " + " · ".join(f"`{k}` {v}" for k, v in sorted(m["problems"].items(), key=lambda kv: -kv[1])))
        lines.append("")
        for r in m["issues"]:
            rows, _ = _rows(home / r["job"] / "problems.jsonl")
            lines += [f"- #{r['number']} 시도 {p.get('attempt')} · `{p.get('kind')}`: {_one_line(p.get('summary', ''))}" for p in rows if "kind" in p]
    else:
        lines.append("기록된 문제가 없다.")
    lines += ["", "## 성능", "", "| 단계 · 모델 | 호출 | 합계(초) | 평균(초) | 입출력 토큰 |", "|---|---|---|---|---|"]
    lines += [f"| {_cell(k)} | {v['calls']} | {v['sec']} | {v['avg_sec']} | {v['tokens']:,} |" for k, v in m["roles"].items()]
    if m.get("prompts"):
        lines += ["", "## 프롬프트", "", "| 틀@버전 | 호출 | 평균 글자 | 입출력 토큰 | 평균(초) |", "|---|---|---|---|---|"]
        lines += [f"| `{k}` | {v['calls']} | {v['avg_chars']:,} | {v['tokens']:,} | {v['avg_sec']} |" for k, v in m["prompts"].items()]
        if m.get("largest_parts"):
            lines += ["", "가장 큰 자료: " + " · ".join(f"#{x['issue']} {x['step']}.{x['part']} {x['chars']:,}자" for x in m["largest_parts"][:3])]
        if m.get("cut_parts"):
            lines += ["", f"잘린 자료 {m['cut_parts']}건: 모델이 전체를 받지 못한 호출이 있다."]
    if m.get("cost_usd"):
        lines += ["", f"비용 참고값 ${m['cost_usd']}. CLI 가 계산한 값이고 구독의 실제 청구액이 아니다."]
    if plan and plan.get("next"):
        lines += ["", "## 총괄의 다음 제안", ""] + [f"- {_one_line(x)}" for x in plan["next"]]
    lines += ["", "## 실행 조건", "", f"- 시작 커밋 `{run.get('start_commit')}`", f"- 실행기 커밋 `{run.get('runner_commit')}`", f"- 역할별 모델 `{json.dumps(run.get('models') or {}, ensure_ascii=False)}`", ""]
    return "\n".join(lines)


def _inline(text: str) -> str:
    text = html.escape(text, quote=False)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    return re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)


def to_html(markdown: str) -> str:
    """이 보고서가 쓰는 제목 · 표 · 목록 · 문단만 옮긴다. 외부 자원을 쓰지 않는다."""
    out, lines, i, title = [], markdown.splitlines(), 0, "자동화 실행 보고서"
    while i < len(lines):
        x = lines[i]
        if not x.strip():
            i += 1
        elif x.startswith("# "):
            title = x[2:]
            out.append(f"<h1>{_inline(title)}</h1>")
            i += 1
        elif x.startswith("## "):
            out.append(f"<h2>{_inline(x[3:])}</h2>")
            i += 1
        elif x.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append([c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", lines[i].strip().strip("|"))])
                i += 1
            head = "".join(f"<th>{_inline(c)}</th>" for c in rows[0])
            body = "".join("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>" for r in rows[2:])
            out.append(f'<div class="wrap"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>')
        elif x.startswith("- "):
            items = []
            while i < len(lines) and lines[i].startswith("- "):
                items.append(f"<li>{_inline(lines[i][2:])}</li>")
                i += 1
            out.append("<ul>" + "".join(items) + "</ul>")
        else:
            out.append(f"<p>{_inline(x)}</p>")
            i += 1
    style = ("body{margin:0;background:#F7F5F0;color:#14233A;font-family:'Malgun Gothic',sans-serif;font-size:15px;line-height:1.65}"
             "main{max-width:980px;margin:0 auto;padding:28px 18px 60px}h1{font-size:24px;margin:0 0 8px}h2{font-size:18px;margin:30px 0 10px}"
             ".wrap{overflow-x:auto;background:#fff;border:1px solid #E2DED4;border-radius:12px;margin:10px 0}table{border-collapse:collapse;width:100%;font-size:14px}"
             "th,td{text-align:left;padding:8px 11px;border-bottom:1px solid #E2DED4;vertical-align:top}th{background:#EFECE4;white-space:nowrap}tr:last-child td{border-bottom:0}"
             "code{background:#EFECE4;padding:1px 5px;border-radius:5px;font-size:.92em}")
    return (f'<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{html.escape(title)}</title><style>{style}</style></head><body><main>{''.join(out)}</main></body></html>\n")


def write_report(run_dir: Path, home: Path) -> bool:
    """report.md · report.html · metrics.json · runs/index.jsonl 을 쓴다. 실패하면 False 이고 예외를 내지 않는다."""
    run_dir, home = Path(run_dir), Path(home)
    try:
        run = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
        metrics = build_metrics(run_dir, home)
        text = render_report(run, metrics, home)
        (run_dir / "report.md").write_text(text, encoding="utf-8")
        (run_dir / "report.html").write_text(to_html(text), encoding="utf-8")
        (run_dir / "metrics.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=1), encoding="utf-8")
        index = run_dir.parent / "index.jsonl"
        rows, _ = _rows(index)
        rows = [r for r in rows if r.get("id") != metrics["id"]]
        rows.append({k: metrics.get(k) for k in ("id", "repo", "status", "started_at", "sec", "counts", "first_try", "problems", "limit_waits")})
        index.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        return True
    except Exception:  # noqa: BLE001 — 보고서를 못 써도 실행의 끝 상태는 바뀌지 않는다
        return False
