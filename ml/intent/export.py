"""학습한 의도 분류기를 ONNX int8 로 줄이고, 크기 · CPU 속도 · 정확도가 그대로인지 잰다.

    python ml/intent/export.py     ml/intent/out/ → ml/intent/out/intent-int8.onnx
"""
from __future__ import annotations

import time
from pathlib import Path

import numpy as np
import onnxruntime as ort
import torch
from onnxruntime.quantization import QuantType, quantize_dynamic
from transformers import AutoModelForSequenceClassification, AutoTokenizer

from train import HERE, INTENTS, MAX_LEN, OUT, read_scenarios, read_tsv


def main() -> None:
    tok = AutoTokenizer.from_pretrained(OUT)
    model = AutoModelForSequenceClassification.from_pretrained(OUT).eval()
    fp32, int8 = OUT / "intent-fp32.onnx", OUT / "intent-int8.onnx"
    dummy = tok(["예시 문장"], return_tensors="pt", padding="max_length", max_length=MAX_LEN)
    names = ["input_ids", "attention_mask", "token_type_ids"]
    torch.onnx.export(model, tuple(dummy[n] for n in names), str(fp32), input_names=names, output_names=["logits"],
                      dynamic_axes={n: {0: "batch", 1: "seq"} for n in names} | {"logits": {0: "batch"}}, opset_version=17)
    quantize_dynamic(str(fp32), str(int8), weight_type=QuantType.QInt8)

    dev = read_tsv(HERE / "data" / "dev.tsv")
    texts = [t for t, _ in dev] + [t for _, t, _ in read_scenarios()]
    gold = [g for _, g in dev] + [g for _, _, g in read_scenarios()]
    torch.set_num_threads(4)
    for name, run in [("torch fp32", None), ("onnx int8", ort.InferenceSession(str(int8), providers=["CPUExecutionProvider"]))]:
        preds, times = [], []
        for t in texts:   # 실제처럼 한 문장씩
            enc = tok([t], truncation=True, max_length=MAX_LEN, return_tensors="np" if run else "pt")
            start = time.perf_counter()
            if run:
                logits = run.run(None, {n: enc[n].astype(np.int64) for n in names})[0]
            else:
                with torch.no_grad():
                    logits = model(**enc).logits.numpy()
            times.append((time.perf_counter() - start) * 1000)
            preds.append(INTENTS[int(logits.argmax())])
        acc = np.mean([p == g for p, g in zip(preds, gold)])
        print(f"{name}: 정확도 {acc:.3f} · 한 문장 평균 {np.mean(times[5:]):.1f}ms · 최대 {np.max(times[5:]):.1f}ms (CPU)")
    for f in (OUT / "model.safetensors", fp32, int8):
        print(f"{f.name}: {f.stat().st_size / 1e6:.1f}MB")


if __name__ == "__main__":
    main()
