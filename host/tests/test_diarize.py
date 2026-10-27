"""화자 구분 모듈 시험. 실제 모델은 내 PC 의 local/diarize/ 에 있을 때만 돌린다."""

import shutil
import subprocess
from pathlib import Path

import pytest

from agent_host.diarize import SherpaDiarizer, Turn, diarizer_from_env, renumber

REPO = Path(__file__).resolve().parents[2]
MODELS = REPO / "local" / "diarize"
RECORDING = REPO / "local" / "stt" / "01-coupon.mp3"


def test_renumber_in_order_of_appearance():
    turns = [Turn(0, 1, 0), Turn(1, 2, 2), Turn(2, 3, 0), Turn(3, 4, 2)]
    assert [t.speaker for t in renumber(turns)] == [1, 2, 1, 2]


def test_off_or_missing_models_gives_none(tmp_path):
    assert diarizer_from_env({"DIARIZE": "off", "DIARIZE_MODELS": str(MODELS)}) is None
    assert diarizer_from_env({"DIARIZE_MODELS": str(tmp_path / "없음")}) is None


@pytest.mark.skipif(not (MODELS / "emb.onnx").is_file() or not RECORDING.is_file() or shutil.which("ffmpeg") is None,
                    reason="화자 구분 모델 · 사람 녹음이 이 PC 에 없다")
def test_real_recording_has_two_speakers(tmp_path):
    wav = tmp_path / "01.wav"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(RECORDING), "-ac", "1", "-ar", "16000",
                    "-c:a", "pcm_s16le", str(wav)], check=True)
    turns = diarizer_from_env({"DIARIZE_MODELS": str(MODELS)})(wav)
    assert {t.speaker for t in turns} == {1, 2} and len(turns) >= 20
    assert all(t.end > t.start for t in turns)


def test_sherpa_needs_model_files(tmp_path):
    from agent_host.diarize import DiarizeUnavailable

    with pytest.raises(DiarizeUnavailable):
        SherpaDiarizer(tmp_path)
