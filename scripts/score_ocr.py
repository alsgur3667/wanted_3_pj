"""OCR 모델 비교 채점 — 저장된 출력(docs/tests/results/ocr-*.json)과 정답 글로 장마다 글자 정확도를 센다.

    python scripts/score_ocr.py docs/tests/results/ocr-models-20261023.json

정확도 = (1 - 글자 오류율) × 100. 글자 오류율은 받아쓰기 비교와 같은 compare_stt.cer(공백 · 문장부호를 뺀 편집 거리)다.
모델을 부르지 않는다. 출력이 없는 이미지는 0점이다. 설명: docs/tests/ocr/README.md
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from compare_stt import cer


def score(data: dict, truth: dict[str, str]) -> list[dict]:
    rows = []
    for m in data["models"]:
        outs = m.get("outputs", {})
        per = [round((1 - cer(ref, outs.get(img, {}).get("text", ""))) * 100, 1) for img, ref in truth.items()]
        secs = [outs[img]["sec"] for img in truth if img in outs]
        rows.append({"name": m["name"], "gpu_mib": m.get("gpu_mib"), "per_image": per,
                     "mean": round(sum(per) / len(per), 1), "sec": round(sum(secs) / len(secs), 2) if secs else None})
    return rows


def to_md(rows: list[dict], images: list[str]) -> str:
    head = "| 모델 | " + " | ".join(images) + " | 평균 | 장당 초 | GPU |\n|---|" + "---|" * (len(images) + 3)
    lines = [f"| {r['name']} | " + " | ".join(f"{p:.1f}" for p in r["per_image"]) + f" | {r['mean']:.1f} | "
             + (f"{r['sec']}" if r["sec"] is not None else "—") + " | "
             + (f"{r['gpu_mib'] / 1024:.1f}GB" if r["gpu_mib"] else "—") + " |" for r in rows]
    return "\n".join([head, *lines])


def main(argv: list[str] | None = None) -> str:
    path = Path((argv or sys.argv[1:])[0])
    data = json.loads(path.read_text(encoding="utf-8"))
    truth = json.loads((path.parent / data["truth"]).read_text(encoding="utf-8"))
    md = to_md(score(data, truth), list(truth))
    print(md)
    return md


if __name__ == "__main__":
    main()
