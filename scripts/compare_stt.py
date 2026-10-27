"""받아쓰기(STT) 엔진 비교 (설계: docs/superpowers/specs/2026-10-27-meeting-stt-design.md «성능 비교»).

    python scripts/compare_stt.py --engines docs/tests/stt/engines.yaml --audio local/stt              엔진 전부
    python scripts/compare_stt.py --engines docs/tests/stt/engines.yaml --audio local/stt --only turbo --gpu-note "GPU 1 3.9GB"
    python scripts/compare_stt.py ... --upload http://127.0.0.1:8240     결과를 대시보드에도 올린다(ops.py tunnel dashboard)

같은 녹음을 엔진마다 호스트와 같은 방법(30초 조각 → /audio/transcriptions)으로 받아쓰고, 정답 글이 있으면 글자 오류율(CER)을 잰다.
녹음 · 정답 글은 저장소 밖(local/stt/)에 둔다. 정답 글은 local/stt/<이름>.ref.txt → docs/tests/stt/meetings/<이름>.ref.txt 순서로 찾는다.
결과: docs/tests/results/stt-<날짜-시각>.json · .md — 실행마다 새로 만들고 덮어쓰지 않는다. 머리에 엔진 · 녹음 · GPU 메모 · 커밋을 적는다.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
HOST = ROOT / "host"
RESULTS = ROOT / "docs" / "tests" / "results"
MEETINGS = ROOT / "docs" / "tests" / "stt" / "meetings"
AUDIO_EXT = {".m4a", ".mp3", ".wav", ".webm", ".ogg"}

if str(HOST) not in sys.path:
    sys.path.insert(0, str(HOST))
from agent_host.transcribe import SttClient, TranscribeError, clock, transcribe  # noqa: E402

_DROP = re.compile(r"[\s\.,!?…·~\-—\"'“”‘’()\[\]«»:;]")


def cer(ref: str, hyp: str) -> float:
    """글자 오류율: 공백 · 문장부호를 뺀 글자로 편집 거리 ÷ 정답 글자 수."""
    a, b = _DROP.sub("", ref), _DROP.sub("", hyp)
    if not a:
        return 0.0 if not b else 1.0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return round(prev[-1] / len(a), 4)


def find_ref(audio: Path, meetings: Path = MEETINGS) -> str | None:
    for path in (audio.with_suffix(".ref.txt"), Path(meetings) / f"{audio.stem}.ref.txt"):
        if path.is_file():
            return path.read_text(encoding="utf-8")
    return None


def load_speakers(name: str, meetings: Path = MEETINGS) -> list[tuple[str, str]] | None:
    """대본 줄마다 말한 사람(NN-이름.speakers.yaml). 없으면 None."""
    path = Path(meetings) / f"{name}.speakers.yaml"
    if not path.is_file():
        return None
    return [(x["who"], x["text"]) for x in yaml.safe_load(path.read_text(encoding="utf-8"))["lines"]]


def speaker_acc(ref_lines: list[tuple[str, str]], segments: list[dict]) -> float | None:
    """화자 정확도: 대본 줄마다 가장 많이 겹치는 받아쓴 조각을 찾고, 화자 번호 ↔ 이름 짝을 가장 많이 맞는 쪽으로 이어
    맞은 줄의 비율을 낸다. 조각에 화자가 없으면 None."""
    from difflib import SequenceMatcher

    segs = [(s["speaker"], _DROP.sub("", s.get("text") or "")) for s in segments if s.get("speaker") is not None]
    if not segs or not ref_lines:
        return None
    pairs = []
    for who, text in ref_lines:
        line = _DROP.sub("", text)
        best = max(segs, key=lambda s: SequenceMatcher(None, line, s[1], autojunk=False)
                   .find_longest_match(0, len(line), 0, len(s[1])).size)
        pairs.append((best[0], who))
    counts: dict[tuple[int, str], int] = {}
    for p in pairs:
        counts[p] = counts.get(p, 0) + 1
    mapping, used = {}, set()
    for (spk, who), _ in sorted(counts.items(), key=lambda kv: -kv[1]):
        if spk not in mapping and who not in used:
            mapping[spk], _ = who, used.add(who)
    return round(sum(mapping.get(spk) == who for spk, who in pairs) / len(pairs), 4)


def load_engines(path: Path) -> list[dict]:
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))["engines"]


def make_client(engine: dict) -> SttClient:
    key = os.environ.get(engine["api_key_env"], "") if engine.get("api_key_env") else ""
    return SttClient(engine["base_url"], engine["model"], api_key=key)


def _commit() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                              timeout=10).stdout.strip() or "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def run(engines: list[dict], audio_dir: Path, gpu_note: str = "", client_for=make_client, diarizer=None,
        prompt: str = "") -> dict:
    """녹음 폴더의 녹음을 엔진마다 받아쓴다. 실패한 엔진 · 녹음은 error 로 남기고 다음으로 간다."""
    audios = sorted(p for p in Path(audio_dir).iterdir() if p.suffix.lower() in AUDIO_EXT)
    rows = []
    for engine in engines:
        client = client_for(engine)
        for audio in audios:
            ref = find_ref(audio)
            row = {"engine": engine["name"], "model": engine["model"], "audio": audio.name}
            try:
                t = transcribe(audio, client, diarizer=diarizer, prompt=prompt)
                hyp = " ".join(s.text for s in t.segments if s.ok)
                row.update(duration=round(t.duration, 2), elapsed=round(t.elapsed, 2),
                           rtf=round(t.elapsed / t.duration, 4) if t.duration else None,
                           cer=cer(ref, hyp) if ref is not None else None, failed=t.failed(), text=t.text(),
                           speakers=t.speakers(), diarized=t.diarized,
                           segments=[{"start": s.start, "end": s.end, "text": s.text, "ok": s.ok, "speaker": s.speaker}
                                     for s in t.segments])
                spk_ref = load_speakers(audio.stem)
                row["speaker_acc"] = speaker_acc(spk_ref, row["segments"]) if spk_ref else None
            except TranscribeError as e:
                row.update(duration=None, elapsed=None, rtf=None, cer=None, failed=None, text="", segments=[],
                           speakers=None, diarized=None, speaker_acc=None, error=str(e))
            rows.append(row)
    meta = {"at": datetime.now().strftime("%Y%m%d-%H%M%S"), "commit": _commit(), "gpu_note": gpu_note,
            "engines": [{k: v for k, v in e.items() if k != "api_key_env"} for e in engines],
            "audio": [{"name": a.name, "ref": find_ref(a) is not None} for a in audios]}
    return {"meta": meta, "runs": rows}


def _fmt(value, pct: bool = False) -> str:
    if value is None:
        return "—"
    return f"{value * 100:.1f}%" if pct else f"{value}"


def to_md(data: dict) -> str:
    m = data["meta"]
    lines = [f"# 받아쓰기 엔진 비교 — {m['at']}", "",
             f"- 커밋: `{m['commit']}`", f"- GPU 메모: {m.get('gpu_note') or '없음'}",
             "- 엔진: " + " · ".join(f"{e['name']}(`{e['model']}`, {e['base_url']})" for e in m["engines"]),
             "- 녹음: " + (" · ".join(f"{a['name']}({'정답 글 있음' if a['ref'] else '정답 글 없음'})" for a in m["audio"])
                         or "없음"),
             "- CER: 정답 글과 비교한 글자 오류율(공백 · 문장부호 제외). 처리 시간 비율: 받아쓴 시간 ÷ 녹음 길이", "",
             "| 엔진 | 모델 | 녹음 | 길이 | CER | 처리 시간 비율 | 걸린 시간(초) | 실패 조각 | 화자 수 | 화자 정확도 | 오류 |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in data["runs"]:
        length = clock(r["duration"]) if r.get("duration") else "—"
        lines.append(f"| {r['engine']} | `{r['model']}` | {r['audio']} | {length} | {_fmt(r.get('cer'), True)} | "
                     f"{_fmt(r.get('rtf'))} | {_fmt(r.get('elapsed'))} | {_fmt(r.get('failed'))} | "
                     f"{_fmt(r.get('speakers'))} | {_fmt(r.get('speaker_acc'), True)} | {r.get('error', '')} |")
    lines += ["", "## 받아쓴 글", ""]
    for r in data["runs"]:
        lines += [f"### {r['engine']} · {r['audio']}", "", "```", r.get("text") or "(없음)", "```", ""]
    return "\n".join(lines)


def write_results(data: dict, folder: Path = RESULTS) -> dict[str, Path]:
    """실행마다 새 파일 한 쌍. 같은 이름이 있으면 -2, -3 … 을 붙인다(덮어쓰지 않는다)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    base, n = f"stt-{data['meta']['at']}", 1
    while (folder / f"{base}{'' if n == 1 else f'-{n}'}.json").exists():
        n += 1
    stem = f"{base}{'' if n == 1 else f'-{n}'}"
    paths = {"json": folder / f"{stem}.json", "md": folder / f"{stem}.md"}
    paths["json"].write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    paths["md"].write_text(to_md(data), encoding="utf-8")
    return paths


def upload(path: Path, dashboard: str, opener=urllib.request.urlopen) -> str:
    req = urllib.request.Request(dashboard.rstrip("/") + "/api/stt", data=Path(path).read_bytes(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with opener(req, timeout=30) as r:
        return json.loads(r.read())["file"]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="받아쓰기 엔진 비교")
    ap.add_argument("--engines", default=str(ROOT / "docs" / "tests" / "stt" / "engines.yaml"))
    ap.add_argument("--audio", default=str(ROOT / "local" / "stt"), help="녹음 폴더(저장소 밖)")
    ap.add_argument("--only", default="", help="엔진 이름(쉼표로 여러 개)")
    ap.add_argument("--gpu-note", default="", help="nvidia-smi 로 잰 값 등 조건 메모")
    ap.add_argument("--upload", default="", help="대시보드 주소(예: http://127.0.0.1:8240)")
    ap.add_argument("--prompt", default="", help="쉼표로 이은 이름(예: 지수,현우,민준). 주면 이름 + 팀 용어(stt_terms.txt)를 처음 문맥으로")
    ap.add_argument("--diarize-threshold", default="0.5", help="화자 나누기 기준값(클수록 화자를 덜 나눈다)")
    ap.add_argument("--diarize", default="", help="화자 구분 모델 폴더(예: local/diarize). 주면 화자 경계로 자르고 화자 정확도를 잰다")
    a = ap.parse_args(argv)
    engines = load_engines(Path(a.engines))
    if a.only:
        wanted = {n.strip() for n in a.only.split(",")}
        engines = [e for e in engines if e["name"] in wanted]
    if not engines:
        print("고른 엔진이 없다")
        return 2
    diarizer = None
    if a.diarize:
        from agent_host.diarize import diarizer_from_env

        diarizer = diarizer_from_env({"DIARIZE_MODELS": a.diarize, "DIARIZE_THRESHOLD": a.diarize_threshold})
        if diarizer is None:
            print("화자 구분 모델을 불러오지 못했다:", a.diarize)
            return 2
    from agent_host.transcribe import stt_prompt

    prompt = stt_prompt([n.strip() for n in a.prompt.split(",")]) if a.prompt else ""
    data = run(engines, Path(a.audio), a.gpu_note, diarizer=diarizer, prompt=prompt)
    data["meta"]["prompt"] = prompt or None
    data["meta"]["diarize"] = f"sherpa-onnx threshold {diarizer.threshold}" if diarizer else None
    paths = write_results(data)
    print("결과:", paths["md"])
    for r in data["runs"]:
        print(f"  {r['engine']:<15} {r['audio']:<24} CER {_fmt(r.get('cer'), True):>7}  비율 {_fmt(r.get('rtf'))}"
              f"  {r.get('error', '')}")
    if a.upload:
        print("대시보드에 올림:", upload(paths["json"], a.upload))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
