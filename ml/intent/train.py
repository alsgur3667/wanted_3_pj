"""의도 분류기 학습 · 평가 — 작은 한국어 모델(KoELECTRA-small)을 9개 의도로 파인튜닝한다.

    python ml/intent/train.py                 학습하고 dev · 시나리오로 평가, 가장 좋은 판을 ml/intent/out/ 에 저장
    python ml/intent/train.py --eval-only     저장한 모델로 평가만

데이터:
- data/train.tsv · data/dev.tsv: 손으로 쓴 문장(intent<TAB>text)
- 시험: docs/tests/scenarios/*.yaml 의 첫 말과 expect.intent(팀이 정한 정답, 학습에는 쓰지 않는다)
의도 이름과 순서는 호스트 흐름(host/agent_host/flow.py INTENTS)과 같다.
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import time
from pathlib import Path

import numpy as np
import torch
import yaml
from transformers import AutoModelForSequenceClassification, AutoTokenizer

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
OUT = HERE / "out"
BASE = "monologg/koelectra-small-v3-discriminator"
INTENTS = ["request", "status", "change", "report", "files", "meeting", "out_of_scope", "chat", "unclear"]
MAX_LEN = 64


def prepare_base() -> Path:
    """허깅페이스의 BASE 는 pytorch_model.bin 만 있어 transformers 가 torch 2.6 미만에서 읽기를 거부한다.
    가중치만(weights_only) 한 번 읽어 safetensors 로 base/ 에 바꿔 둔다."""
    from huggingface_hub import hf_hub_download
    from safetensors.torch import save_file
    from transformers import AutoConfig

    base = HERE / "base"
    if not (base / "model.safetensors").exists():
        base.mkdir(exist_ok=True)
        sd = torch.load(hf_hub_download(BASE, "pytorch_model.bin"), map_location="cpu", weights_only=True)
        save_file({k: v.contiguous() for k, v in sd.items()}, str(base / "model.safetensors"))
        AutoConfig.from_pretrained(BASE).save_pretrained(base)
        AutoTokenizer.from_pretrained(BASE).save_pretrained(base)
    return base


def read_tsv(path: Path) -> list[tuple[str, str]]:
    with path.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    for r in rows:
        assert r["intent"] in INTENTS, r
    return [(r["text"].strip(), r["intent"]) for r in rows]


def read_scenarios() -> list[tuple[str, str, str]]:
    """(id, 첫 말, 기대 의도). 두 번째 말부터는 앞 대화에 기대므로 첫 말만 본다."""
    items = []
    for f in sorted((ROOT / "docs" / "tests" / "scenarios").glob("*.yaml")):
        for s in yaml.safe_load(f.read_text(encoding="utf-8")):
            intent = (s.get("expect") or {}).get("intent")
            if intent in INTENTS and s.get("turns"):
                items.append((s["id"], s["turns"][0], intent))
    return items


def similar(a: str, b: str, limit: float = 0.35) -> bool:
    """글자 두 개씩 묶은 조각이 limit 이상 겹치면 거의 같은 문장으로 본다(띄어쓰기 무시)."""
    ga, gb = ({s[i:i + 2] for i in range(len(s) - 1)} for s in (a.replace(" ", ""), b.replace(" ", "")))
    return len(ga & gb) / max(1, len(ga | gb)) >= limit


def predict(model, tok, texts: list[str], device) -> np.ndarray:
    model.eval()
    probs = []
    with torch.no_grad():
        for i in range(0, len(texts), 64):
            enc = tok(texts[i:i + 64], padding=True, truncation=True, max_length=MAX_LEN, return_tensors="pt").to(device)
            probs.append(torch.softmax(model(**enc).logits, -1).cpu().numpy())
    return np.concatenate(probs)


def accuracy(probs: np.ndarray, gold: list[str]) -> float:
    return float(np.mean([INTENTS[p] == g for p, g in zip(probs.argmax(-1), gold)]))


def report(model, tok, device, dev, scenarios, gen_test=(), human_test=()) -> dict:
    dev_p = predict(model, tok, [t for t, _ in dev], device)
    sc_p = predict(model, tok, [t for _, t, _ in scenarios], device)
    rows = []
    for (sid, text, gold), p in zip(scenarios, sc_p):
        rows.append({"id": sid, "text": text, "gold": gold, "pred": INTENTS[p.argmax()], "conf": round(float(p.max()), 3)})
    return {"dev_acc": accuracy(dev_p, [g for _, g in dev]),
            "scenario_acc": accuracy(sc_p, [g for _, _, g in scenarios]), "scenarios": rows,
            "gen_test_acc": accuracy(predict(model, tok, [t for t, _ in gen_test], device), [g for _, g in gen_test])
            if gen_test else None,
            "human_test_acc": accuracy(predict(model, tok, [t for t, _ in human_test], device), [g for _, g in human_test])
            if human_test else None}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=20)
    ap.add_argument("--lr", type=float, default=1e-4)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--eval-only", action="store_true")
    ap.add_argument("--gen", action="store_true", help="로컬 모델이 만든 data/gen_train.tsv 도 학습에 쓴다")
    args = ap.parse_args()

    random.seed(args.seed); np.random.seed(args.seed); torch.manual_seed(args.seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    train, dev, scenarios = read_tsv(HERE / "data" / "train.tsv"), read_tsv(HERE / "data" / "dev.tsv"), read_scenarios()
    gen_test = read_tsv(HERE / "data" / "gen_test.tsv") if (HERE / "data" / "gen_test.tsv").exists() else []
    # 사람(민혁)이 코딩 에이전트에게 한 말 중 9가지 의도에 맞는 것. 개인 대화라 저장소에 넣지 않고 out/ 에만 둔다
    human_test = read_tsv(OUT / "human_test.tsv") if (OUT / "human_test.tsv").exists() else []
    if args.gen:
        train += read_tsv(HERE / "data" / "gen_train.tsv")
    leaked = {t for t, _ in train} & ({t for t, _ in dev + gen_test + human_test} | {t for _, t, _ in scenarios})
    assert not leaked, f"학습 문장이 평가에 섞임: {leaked}"
    near = [(t, x) for t, _ in train + dev for _, x, _ in scenarios if similar(t, x)]
    assert not near, f"시나리오와 거의 같은 문장: {near}"
    print(f"학습 {len(train)} · dev {len(dev)} · 시나리오 {len(scenarios)} · 생성 시험 {len(gen_test)} · 사람 시험 {len(human_test)} · 장치 {device}")

    if args.eval_only:
        tok = AutoTokenizer.from_pretrained(OUT)
        model = AutoModelForSequenceClassification.from_pretrained(OUT).to(device)
        print(json.dumps(report(model, tok, device, dev, scenarios, gen_test, human_test), ensure_ascii=False, indent=1))
        return

    base = prepare_base()
    tok = AutoTokenizer.from_pretrained(base)
    model = AutoModelForSequenceClassification.from_pretrained(
        base, num_labels=len(INTENTS), id2label=dict(enumerate(INTENTS)), label2id={n: i for i, n in enumerate(INTENTS)},
    ).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.01)
    steps = args.epochs * ((len(train) + 15) // 16)
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1.0, s / (0.1 * steps)) * max(0.0, (steps - s) / steps))

    best, start = -1.0, time.time()
    for epoch in range(1, args.epochs + 1):
        model.train()
        random.shuffle(train)
        for i in range(0, len(train), 16):
            batch = train[i:i + 16]
            enc = tok([t for t, _ in batch], padding=True, truncation=True, max_length=MAX_LEN, return_tensors="pt").to(device)
            labels = torch.tensor([INTENTS.index(g) for _, g in batch], device=device)
            loss = model(**enc, labels=labels).loss
            loss.backward(); opt.step(); sched.step(); opt.zero_grad()
        r = report(model, tok, device, dev, scenarios)
        print(f"epoch {epoch:2d} loss {loss.item():.3f} dev {r['dev_acc']:.3f} 시나리오 {r['scenario_acc']:.3f}")
        if r["dev_acc"] > best:   # 고르는 기준은 dev 만. 시나리오는 시험이라 고르는 데 쓰지 않는다
            best = r["dev_acc"]
            model.save_pretrained(OUT); tok.save_pretrained(OUT)

    model = AutoModelForSequenceClassification.from_pretrained(OUT).to(device)
    final = report(model, tok, device, dev, scenarios, gen_test, human_test)
    final.update(base=BASE, epochs=args.epochs, lr=args.lr, seed=args.seed, gen=args.gen, train=len(train), seconds=round(time.time() - start))
    (OUT / "report.json").write_text(json.dumps(final, ensure_ascii=False, indent=1), encoding="utf-8")
    gen_acc = f" · 생성 시험 {final['gen_test_acc']:.3f}" if gen_test else ""
    gen_acc += f" · 사람 시험 {final['human_test_acc']:.3f}" if human_test else ""
    print(f"고른 판: dev {final['dev_acc']:.3f} · 시나리오 {final['scenario_acc']:.3f}{gen_acc}")
    for row in final["scenarios"]:
        if row["pred"] != row["gold"]:
            print(f"  틀림 {row['id']}: {row['gold']} → {row['pred']} ({row['conf']}) {row['text'][:40]}")


if __name__ == "__main__":
    main()
