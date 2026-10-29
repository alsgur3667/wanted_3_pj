"""비슷한 이슈 찾기 기준값 정하기(#151) — docs/tests/similar/pairs.yaml 의 말과 시연 저장소 이슈 제목의 유사도를 재고,
기준값마다 틀린 쌍(같은 일인데 놓침 · 다른 일인데 짝지음)을 센다.

    python server/ops.py tunnel embed      # 다른 창에서. 서버 embed 가 켜져 있어야 한다(#97 에 시작 댓글)
    python scripts/calibrate_similar.py [--base-url http://127.0.0.1:8220/v1]

결과는 실행마다 새 파일 docs/tests/results/<날짜-시각>-similar-calibrate.json · .md 로 남는다.
호스트와 같은 비교(embed.py · trackers._closest: 이슈 쪽은 제목만)를 쓴다.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
PAIRS = ROOT / "docs/tests/similar/pairs.yaml"
RESULTS = ROOT / "docs/tests/results"
STEPS = [round(0.50 + i / 100, 2) for i in range(41)]   # 0.50 ~ 0.90


def sweep(scores: dict[str, dict[str, float]], truth: dict[str, set[str]], steps: list[float]) -> list[dict]:
    """기준값마다: 놓친 쌍 · 잘못 짝지은 쌍 · 말 전체가 맞은 수(짝지은 이슈 묶음이 정답과 같음)."""
    rows = []
    for t in steps:
        missed, wrong, correct = [], [], 0
        for qid, per in scores.items():
            picked = {k for k, s in per.items() if s >= t}
            missed += [f"{qid}→{k}" for k in sorted(truth[qid] - picked)]
            wrong += [f"{qid}→{k}" for k, _ in sorted(per.items(), key=lambda kv: -kv[1]) if k in picked - truth[qid]]
            correct += picked == truth[qid]
        rows.append({"min": t, "missed": len(missed), "wrong": len(wrong), "missed_pairs": missed,
                     "wrong_pairs": wrong, "correct_texts": correct, "texts": len(scores)})
    return rows


def best(rows: list[dict]) -> dict:
    """틀린 쌍(놓침 + 짝지음)이 가장 적은 기준값들의 범위와 그 가운데 값."""
    low = min(r["missed"] + r["wrong"] for r in rows)
    span = [r["min"] for r in rows if r["missed"] + r["wrong"] == low]
    mid = span[len(span) // 2] if len(span) % 2 else round((span[len(span) // 2 - 1] + span[len(span) // 2]) / 2, 2)
    return {"min": mid, "errors": low, "range": [span[0], span[-1]]}


def to_md(rows: list[dict], pick: dict) -> str:
    lines = ["| 기준값 | 놓침 | 잘못 짝지음 | 말 전체가 맞음 | 틀린 쌍 |", "|---|---|---|---|---|"]
    for r in rows:
        pairs = ", ".join(r["missed_pairs"] + r["wrong_pairs"]) or "—"
        lines.append(f"| {r['min']:.2f} | {r['missed']} | {r['wrong']} | {r['correct_texts']} / {r['texts']} | {pairs} |")
    return (f"고른 기준값: **{pick['min']:.2f}** (틀린 쌍 {pick['errors']}개, 같은 수로 틀리는 범위 "
            f"{pick['range'][0]:.2f} ~ {pick['range'][1]:.2f})\n\n" + "\n".join(lines))


def _scores(base_url: str, pairs: list[dict], titles: dict[str, str]) -> dict[str, dict[str, float]]:
    sys.path.insert(0, str(ROOT / "host"))
    from agent_host.embed import Embedder, cosine

    e = Embedder(base_url)
    keys = list(titles)
    out = {}
    for p in pairs:
        vectors = e.embed([p["text"]] + [titles[k] for k in keys])
        out[p["id"]] = {k: round(cosine(vectors[0], v), 4) for k, v in zip(keys, vectors[1:])}
    return out


def main(argv: list[str] | None = None) -> Path:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:8220/v1")
    a = ap.parse_args(argv)
    sys.path.insert(0, str(ROOT / "scripts"))
    from seed_demo_repo import DEMO

    titles = {f"#{n}": i["title"] for n, i in enumerate(DEMO["issues"], start=1)}
    pairs = yaml.safe_load(PAIRS.read_text(encoding="utf-8"))
    scores = _scores(a.base_url, pairs, titles)
    rows = sweep(scores, {p["id"]: set(p["same"]) for p in pairs}, STEPS)
    pick = best(rows)
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, cwd=ROOT).stdout.strip()
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
    out = RESULTS / f"{stamp}-similar-calibrate"
    RESULTS.mkdir(parents=True, exist_ok=True)
    out.with_suffix(".json").write_text(json.dumps({"commit": commit, "base_url": a.base_url, "pairs": str(PAIRS.relative_to(ROOT)),
                                                    "titles": titles, "scores": scores, "rows": rows, "pick": pick},
                                                   ensure_ascii=False, indent=1), encoding="utf-8")
    head = (f"# 비슷한 이슈 기준값 — {stamp}\n\n조건: KURE-v1(팀 서버 embed), 이슈 쪽은 제목만, 커밋 `{commit}`, "
            f"정답 `{PAIRS.relative_to(ROOT).as_posix()}`({len(pairs)}개)\n\n")
    out.with_suffix(".md").write_text(head + to_md(rows, pick) + "\n", encoding="utf-8")
    print(head + to_md([r for r in rows if r["min"] in (0.55, 0.60, 0.65, 0.70, 0.75)], pick))
    return out


if __name__ == "__main__":
    main()
