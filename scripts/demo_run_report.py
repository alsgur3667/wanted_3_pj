"""시연 한 번의 기록을 대본 장면별 표로 남긴다 — 서버 모델과 OpenAI 를 같은 대본으로 비교할 때(11/02).

    python scripts/demo_run_report.py --since "2026-11-02 13:32" --until "2026-11-02 13:40" --label qwen
    python scripts/demo_run_report.py --since ... --until ... --label gpt --script docs/demo/play/00-full-day.json

- 읽는 곳: 운영 대시보드 API(대시보드 터널, 기본 http://127.0.0.1:8240 — DASH_URL 로 바꾼다)의 턴(경로 기록) · 호출 기록
- 시각은 한국 시각으로 넣는다(+00:00 이 붙은 ISO 면 그대로 UTC)
- 장면은 대본의 대사와 턴의 사람 말을 맞춰 찾는다. 팀 채팅(@매니저 없음)은 턴이 없는 것이 맞다
- 결과: docs/tests/results/YYYY-MM-DD-HHMM-demo-<label>.json · .md · .html. 같은 이름이 있으면 -2 … 를 붙인다(덮어쓰지 않는다)
- 답이 맞았는지는 사람이 본다. 이 스크립트는 경로 · 도구 · 결과 · 호출 수 · 토큰 · 시간 · 답 앞부분을 모은다
"""
from __future__ import annotations

import argparse
import html as _html
import json
import os
import subprocess
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "docs" / "tests" / "results"
DEFAULT_SCRIPT = ROOT / "docs" / "demo" / "play" / "00-full-day.json"
KST = timezone(timedelta(hours=9))
SLACK = timedelta(seconds=2)   # 턴이 끝난 뒤 조금 늦게 찍힌 호출도 그 턴에 넣는다(대시보드와 같다)


def to_utc(text: str) -> str:
    t = datetime.fromisoformat(text.strip().replace(" ", "T"))
    if t.tzinfo is None:
        t = t.replace(tzinfo=KST)
    return t.astimezone(timezone.utc).isoformat()


def _when(ts: str) -> datetime:
    t = datetime.fromisoformat(ts)
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def _is_stt(c: dict) -> bool:
    return (c.get("path") or "") == "audio/transcriptions"


def _is_embed(c: dict) -> bool:
    return (c.get("path") or "") == "embeddings"


def _turn_calls(turn: dict, calls: list[dict]) -> list[dict]:
    """그 턴의 호출. 받아쓰기(STT)는 경로 기록이 시작되기 전에 끝나므로(녹음을 먼저 받아쓴다) 턴 시작 전 15분 안의 것도 묶는다."""
    start = _when(turn["ts"])
    end = start + timedelta(milliseconds=turn.get("ms") or 0) + SLACK
    def mine(c):
        lo = start - timedelta(minutes=15) if _is_stt(c) else start
        return c.get("conversation") == turn.get("conversation") and lo <= _when(c["ts"]) <= end
    return sorted((c for c in calls if mine(c)), key=lambda c: c["ts"])


def build(steps: list[dict], turns: list[dict], calls: list[dict], since: str, until: str, label: str,
          commit: str = "") -> dict:
    lo, hi = _when(since), _when(until)
    turns = sorted((t for t in turns if lo <= _when(t["ts"]) <= hi), key=lambda t: t["ts"])
    calls = [c for c in calls if lo - timedelta(minutes=2) <= _when(c["ts"]) <= hi + timedelta(minutes=5)]
    used: set[int] = set()
    assigned: list[dict] = []   # 장면(턴)에 묶인 호출 — 합계는 이것만 센다(바로 이어진 다른 실행을 섞지 않게)
    scenes = []
    for n, step in enumerate(steps, 1):
        silent = step["channel"] == "팀 채팅" and "@매니저" not in step["text"]
        turn = None
        for i, t in enumerate(turns):
            if i not in used and t.get("text") == step["text"] and t.get("account") == step["account"]:
                turn, _ = t, used.add(i)
                break
        row = {"n": n, "account": step["account"], "channel": step["channel"], "text": step["text"],
               "expect": step.get("note", ""), "expect_silent": silent, "turn": turn is not None}
        if turn is None:
            row["turn"] = None
            scenes.append(row)
            continue
        mine = _turn_calls(turn, calls)
        assigned += mine
        llm = [c for c in mine if not _is_stt(c) and not _is_embed(c)]
        answer = next((c.get("reply_head") or "" for c in reversed(llm) if not (c.get("reply_head") or "").startswith("[도구 호출]")
                       and not (c.get("reply_head") or "").lstrip().startswith("{")), "")
        row.update({
            "intent": turn.get("intent"), "node": turn.get("node"), "result": turn.get("result"),
            "tools": [f"{t['name']} {'✓' if t.get('ok') else '✗'}{'승인' if t.get('approval') else ''}"
                      for t in turn.get("tools") or []],
            "llm_calls": turn.get("llm_calls"), "ms": turn.get("ms"),
            "prompt_tokens": sum(c.get("prompt_tokens") or 0 for c in llm),
            "completion_tokens": sum(c.get("completion_tokens") or 0 for c in llm),
            "max_call_ms": max((c.get("total_ms") or 0 for c in llm), default=0),
            "answer": answer, "error": turn.get("error") or "",
        })
        scenes.append(row)
    llm_calls = [c for c in assigned if not _is_stt(c) and not _is_embed(c)]
    stt = [c for c in assigned if _is_stt(c)]
    return {
        "meta": {"label": label, "since": since, "until": until, "commit": commit,
                 "models": sorted({c.get("model") or "" for c in llm_calls}),
                 "made": datetime.now(timezone.utc).isoformat(timespec="seconds")},
        "scenes": scenes,
        "totals": {"turns": len(turns), "llm_calls": len(llm_calls),
                   "errors": sum(c.get("status") != "ok" for c in llm_calls),
                   "prompt_tokens": sum(c.get("prompt_tokens") or 0 for c in llm_calls),
                   "completion_tokens": sum(c.get("completion_tokens") or 0 for c in llm_calls),
                   "max_completion": max((c.get("completion_tokens") or 0 for c in llm_calls), default=0),
                   "max_call_ms": max((c.get("total_ms") or 0 for c in llm_calls), default=0),
                   "stt_chunks": len(stt), "audio_sec": round(sum(c.get("audio_sec") or 0 for c in stt), 2)},
    }


def _kst(ts: str) -> str:
    return _when(ts).astimezone(KST).strftime("%m/%d %H:%M")


def _cells(s: dict) -> list[str]:
    if s.get("turn") is None:
        return [str(s["n"]), s["account"], s["channel"], s["text"],
                "답 없음(맞음)" if s["expect_silent"] else "**턴 기록 없음**", "", "", "", "", "", ""]
    return [str(s["n"]), s["account"], s["channel"], s["text"], f"{s['intent']} → {s['node']}", s["result"] or "",
            ", ".join(s["tools"]) or "—", str(s["llm_calls"]), f"{s['prompt_tokens']:,} / {s['completion_tokens']:,}",
            f"{(s['ms'] or 0) / 1000:.1f}초", (s.get("answer") or "").replace("\n", " ")[:160]]


HEAD = ["#", "누가", "채널", "대사", "의도 → 단계", "결과", "도구", "모델 호출", "입력 / 출력 토큰", "걸린 시간", "답 앞부분"]


def to_markdown(rep: dict) -> str:
    m, t = rep["meta"], rep["totals"]
    lines = [f"# 시연 기록 — {m['label']} ({_kst(m['since'])} ~ {_kst(m['until'])} 한국 시각)", "",
             f"- 모델: {', '.join(m['models']) or '—'}",
             f"- 커밋: `{m['commit'] or '—'}` · 대본: `docs/demo/play/00-full-day.json` · 만든 도구: `scripts/demo_run_report.py`",
             f"- 턴 {t['turns']}개 · 모델 호출 {t['llm_calls']}번(오류 {t['errors']}) · 입력 {t['prompt_tokens']:,} / 출력 {t['completion_tokens']:,}토큰",
             f"- 한 번 답 최대 출력 {t['max_completion']:,}토큰 · 최장 호출 {t['max_call_ms'] / 1000:.1f}초 · 받아쓰기 {t['stt_chunks']}조각 · {t['audio_sec']}초",
             "- 답이 맞았는지는 사람이 본다(아래 «답 앞부분»과 앱 화면)", "",
             "| " + " | ".join(HEAD) + " |", "|" + "---|" * len(HEAD)]
    lines += ["| " + " | ".join(c.replace("|", "\\|") for c in _cells(s)) + " |" for s in rep["scenes"]]
    return "\n".join(lines) + "\n"


def to_html(rep: dict) -> str:
    m, t = rep["meta"], rep["totals"]
    e = _html.escape
    rows = "".join("<tr>" + "".join(f"<td>{e(c).replace('**', '')}</td>" for c in _cells(s)) + "</tr>" for s in rep["scenes"])
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>시연 기록 {e(m['label'])}</title><style>
:root{{--bg:#f6f7f9;--fg:#18212e;--muted:#5b6778;--line:#dde3eb;--card:#fff}}
@media (prefers-color-scheme:dark){{:root{{--bg:#12171f;--fg:#e6ebf2;--muted:#9aa6b8;--line:#2a3442;--card:#1a212c}}}}
body{{margin:0;padding:24px max(16px,3vw);background:var(--bg);color:var(--fg);font:14px/1.6 "Pretendard","Malgun Gothic",sans-serif}}
h1{{font-size:20px;margin:0 0 8px}} ul{{color:var(--muted);margin:0 0 16px;padding-left:18px}}
.wrap{{overflow-x:auto;background:var(--card);border:1px solid var(--line);border-radius:10px}}
table{{border-collapse:collapse;min-width:1100px;width:100%}} th,td{{text-align:left;vertical-align:top;padding:8px 10px;border-bottom:1px solid var(--line)}}
th{{color:var(--muted);font-weight:600;white-space:nowrap}} td:last-child{{min-width:280px}}
</style></head><body>
<h1>시연 기록 — {e(m['label'])} ({e(_kst(m['since']))} ~ {e(_kst(m['until']))} 한국 시각)</h1>
<ul><li>모델: {e(', '.join(m['models']) or '—')} · 커밋 {e(m['commit'] or '—')}</li>
<li>턴 {t['turns']}개 · 모델 호출 {t['llm_calls']}번(오류 {t['errors']}) · 입력 {t['prompt_tokens']:,} / 출력 {t['completion_tokens']:,}토큰</li>
<li>한 번 답 최대 출력 {t['max_completion']:,}토큰 · 최장 호출 {t['max_call_ms'] / 1000:.1f}초 · 받아쓰기 {t['stt_chunks']}조각 · {t['audio_sec']}초</li></ul>
<div class="wrap"><table><thead><tr>{''.join(f'<th>{e(h)}</th>' for h in HEAD)}</tr></thead><tbody>{rows}</tbody></table></div>
</body></html>
"""


def write(rep: dict, folder: Path = RESULTS) -> list[Path]:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"{_when(rep['meta']['since']).astimezone(KST):%Y-%m-%d-%H%M}-demo-{rep['meta']['label']}"
    name, n = stem, 1
    while (folder / f"{name}.json").exists():
        n += 1
        name = f"{stem}-{n}"
    paths = [folder / f"{name}.{ext}" for ext in ("json", "md", "html")]
    paths[0].write_text(json.dumps(rep, ensure_ascii=False, indent=1), encoding="utf-8")
    paths[1].write_text(to_markdown(rep), encoding="utf-8")
    paths[2].write_text(to_html(rep), encoding="utf-8")
    return paths


def _get(url: str):
    with urllib.request.urlopen(url, timeout=15) as r:
        return json.loads(r.read().decode("utf-8"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--since", required=True, help="시작(한국 시각, 예: 2026-11-02 13:32)")
    ap.add_argument("--until", required=True, help="끝(한국 시각)")
    ap.add_argument("--label", required=True, help="결과 이름(예: qwen · gpt)")
    ap.add_argument("--script", default=str(DEFAULT_SCRIPT), help="대본 json")
    ap.add_argument("--commit", default="", help="시연을 돌린 호스트 커밋(비우면 지금 HEAD)")
    args = ap.parse_args(argv)
    dash = os.environ.get("DASH_URL", "http://127.0.0.1:8240").rstrip("/")
    steps = json.loads(Path(args.script).read_text(encoding="utf-8"))["steps"]
    turns = _get(f"{dash}/api/turns?limit=500")
    calls = _get(f"{dash}/api/calls?limit=500")
    commit = args.commit
    try:
        commit = commit or subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    except OSError:
        commit = ""
    rep = build(steps, turns, calls, to_utc(args.since), to_utc(args.until), args.label, commit)
    for p in write(rep):
        print(p.relative_to(ROOT))
    print(to_markdown(rep).split("\n\n", 1)[0])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
