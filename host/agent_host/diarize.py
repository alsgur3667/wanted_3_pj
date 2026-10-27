"""화자 구분: 녹음(16kHz 모노 wav)에서 «누가 언제 말했는지» 구간을 낸다.

설계: docs/superpowers/specs/2026-10-27-meeting-quality-design.md 2절
- 엔진은 입구 하나(Diarizer: wav → [Turn])로 감싼다. 처음 엔진은 sherpa-onnx(pyannote 3 분할 + 화자 특징, ONNX · CPU, 토큰 없음).
- 화자 번호는 «누가 같은 사람인지»만 안다. 이름은 회의 정리 노드가 대화의 단서로 잇는다.
- 모델이 없거나 끄면 None — 받아쓰기는 지금처럼(쉼에서 자르기) 돈다.
- 엔진은 별도 프로세스에서 돈다. sherpa-onnx 의 process 가 GIL 을 놓지 않아, 같은 프로세스에서 돌리면 그동안 호스트 전체
  (다른 사람의 대화 · 승인)가 멈췄다(10/27 검토: 82초 녹음에 약 10초). 한 번에 하나만 돌려 CPU 를 겹쳐 쓰지 않는다.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import threading
import wave
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Protocol

SEGMENTATION = "sherpa-onnx-pyannote-segmentation-3-0/model.onnx"
EMBEDDING = "emb.onnx"   # 3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx 를 이 이름으로 둔다
THRESHOLD = 0.8   # 10/27 사람 녹음 5개: 0.5 는 3명 회의를 5명으로, 0.8 은 화자 수가 모두 맞음(stt-20261027-124439)
THREADS = 8   # 10/27 내 PC 실측: 82초 녹음 8.7초(4개면 11초)


class DiarizeUnavailable(Exception):
    """화자 구분을 쓸 수 없다(모델 없음 · 설치 안 됨)."""


@dataclass(frozen=True)
class Turn:
    start: float
    end: float
    speaker: int


class Diarizer(Protocol):
    def __call__(self, wav: Path) -> list[Turn]: ...


def renumber(turns: list[Turn]) -> list[Turn]:
    """엔진 번호(0 · 2 …)를 나온 순서대로 1부터 다시 매긴다."""
    order: dict[int, int] = {}
    out = []
    for t in sorted(turns, key=lambda t: t.start):
        order.setdefault(t.speaker, len(order) + 1)
        out.append(replace(t, speaker=order[t.speaker]))
    return out


_ONE_AT_A_TIME = threading.Lock()
HOST_DIR = Path(__file__).resolve().parent.parent


class SherpaDiarizer:
    """모델 파일 · 패키지만 확인하고, 엔진은 부를 때마다 별도 프로세스(python -m agent_host.diarize)에서 띄운다."""

    def __init__(self, models: Path, speakers: int | None = None, threads: int = THREADS, timeout: float = 3600,
                 threshold: float = THRESHOLD):
        self.models = Path(models)
        if not (self.models / SEGMENTATION).is_file() or not (self.models / EMBEDDING).is_file():
            raise DiarizeUnavailable(f"화자 구분 모델이 없다: {self.models}")
        if importlib.util.find_spec("sherpa_onnx") is None:
            raise DiarizeUnavailable("sherpa-onnx 가 설치되지 않았다")
        self.speakers, self.threads, self.timeout, self.threshold = speakers, threads, timeout, threshold

    def __call__(self, wav: Path) -> list[Turn]:
        cmd = [sys.executable, "-m", "agent_host.diarize", str(self.models), str(wav), str(self.speakers or 0),
               str(self.threads), str(self.threshold)]
        env = {**os.environ, "PYTHONPATH": str(HOST_DIR), "PYTHONIOENCODING": "utf-8"}
        with _ONE_AT_A_TIME:
            try:
                done = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", timeout=self.timeout,
                                      env=env)
            except subprocess.TimeoutExpired as e:
                raise DiarizeUnavailable("화자 구분이 너무 오래 걸린다") from e
        if done.returncode != 0:
            tail = (done.stderr or "").strip().splitlines()[-1:] or ["알 수 없음"]
            raise DiarizeUnavailable(f"화자 구분 실패: {tail[0][:200]}")
        return renumber([Turn(float(a), float(b), int(c)) for a, b, c in json.loads(done.stdout)])


def _run_engine(models: Path, wav: Path, speakers: int | None, threads: int,
                threshold: float = THRESHOLD) -> list[tuple[float, float, int]]:
    """별도 프로세스 안에서 엔진을 띄워 한 녹음을 처리한다."""
    import numpy as np
    import sherpa_onnx as s

    config = s.OfflineSpeakerDiarizationConfig(
        segmentation=s.OfflineSpeakerSegmentationModelConfig(
            pyannote=s.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(models / SEGMENTATION)),
            num_threads=threads),
        embedding=s.SpeakerEmbeddingExtractorConfig(model=str(models / EMBEDDING), num_threads=threads),
        clustering=s.FastClusteringConfig(num_clusters=speakers or -1, threshold=threshold),
        min_duration_on=0.3, min_duration_off=0.5)
    if not config.validate():
        raise SystemExit("화자 구분 설정이 맞지 않다")
    engine = s.OfflineSpeakerDiarization(config)
    with wave.open(str(wav)) as w:
        if w.getframerate() != engine.sample_rate or w.getnchannels() != 1:
            raise SystemExit("화자 구분은 16kHz 모노 wav 만 받는다")
        samples = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
    return [(round(r.start, 2), round(r.end, 2), int(r.speaker)) for r in engine.process(samples).sort_by_start_time()]


def diarizer_from_env(env) -> Diarizer | None:
    """DIARIZE=off 거나 모델 · 패키지가 없으면 None. DIARIZE_SPEAKERS 를 비우면 화자 수를 알아서 정한다."""
    if (env.get("DIARIZE") or "sherpa").strip().lower() == "off":
        return None
    speakers = (env.get("DIARIZE_SPEAKERS") or "").strip()
    try:
        threshold = float(env.get("DIARIZE_THRESHOLD") or THRESHOLD)
    except ValueError:
        threshold = THRESHOLD
    try:
        return SherpaDiarizer(Path(env.get("DIARIZE_MODELS") or "/models/diarize"),
                              int(speakers) if speakers.isdigit() else None, threshold=threshold)
    except DiarizeUnavailable:
        return None


if __name__ == "__main__":   # python -m agent_host.diarize <모델 폴더> <wav> <화자 수(0=자동)> <스레드>
    _models, _wav, _speakers, _threads, _threshold = sys.argv[1:6]
    print(json.dumps(_run_engine(Path(_models), Path(_wav), int(_speakers) or None, int(_threads), float(_threshold))))
