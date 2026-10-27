"""화자 구분: 녹음(16kHz 모노 wav)에서 «누가 언제 말했는지» 구간을 낸다.

설계: docs/superpowers/specs/2026-10-27-meeting-quality-design.md 2절
- 엔진은 입구 하나(Diarizer: wav → [Turn])로 감싼다. 처음 엔진은 sherpa-onnx(pyannote 3 분할 + 화자 특징, ONNX · CPU, 토큰 없음).
- 화자 번호는 «누가 같은 사람인지»만 안다. 이름은 회의 정리 노드가 대화의 단서로 잇는다.
- 모델이 없거나 끄면 None — 받아쓰기는 지금처럼(쉼에서 자르기) 돈다.
"""

from __future__ import annotations

import wave
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Protocol

SEGMENTATION = "sherpa-onnx-pyannote-segmentation-3-0/model.onnx"
EMBEDDING = "emb.onnx"   # 3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx 를 이 이름으로 둔다
THRESHOLD = 0.5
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


class SherpaDiarizer:
    def __init__(self, models: Path, speakers: int | None = None, threads: int = THREADS):
        models = Path(models)
        if not (models / SEGMENTATION).is_file() or not (models / EMBEDDING).is_file():
            raise DiarizeUnavailable(f"화자 구분 모델이 없다: {models}")
        try:
            import sherpa_onnx as s
        except ImportError as e:
            raise DiarizeUnavailable("sherpa-onnx 가 설치되지 않았다") from e
        config = s.OfflineSpeakerDiarizationConfig(
            segmentation=s.OfflineSpeakerSegmentationModelConfig(
                pyannote=s.OfflineSpeakerSegmentationPyannoteModelConfig(model=str(models / SEGMENTATION)),
                num_threads=threads),
            embedding=s.SpeakerEmbeddingExtractorConfig(model=str(models / EMBEDDING), num_threads=threads),
            clustering=s.FastClusteringConfig(num_clusters=speakers or -1, threshold=THRESHOLD),
            min_duration_on=0.3, min_duration_off=0.5)
        if not config.validate():
            raise DiarizeUnavailable("화자 구분 설정이 맞지 않다")
        self._engine = s.OfflineSpeakerDiarization(config)

    def __call__(self, wav: Path) -> list[Turn]:
        import numpy as np

        with wave.open(str(wav)) as w:
            if w.getframerate() != self._engine.sample_rate or w.getnchannels() != 1:
                raise DiarizeUnavailable("화자 구분은 16kHz 모노 wav 만 받는다")
            samples = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768
        result = self._engine.process(samples).sort_by_start_time()
        return renumber([Turn(round(r.start, 2), round(r.end, 2), int(r.speaker)) for r in result])


def diarizer_from_env(env) -> Diarizer | None:
    """DIARIZE=off 거나 모델 · 패키지가 없으면 None. DIARIZE_SPEAKERS 를 비우면 화자 수를 알아서 정한다."""
    if (env.get("DIARIZE") or "sherpa").strip().lower() == "off":
        return None
    speakers = (env.get("DIARIZE_SPEAKERS") or "").strip()
    try:
        return SherpaDiarizer(Path(env.get("DIARIZE_MODELS") or "/models/diarize"),
                              int(speakers) if speakers.isdigit() else None)
    except DiarizeUnavailable:
        return None
