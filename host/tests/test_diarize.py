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


@pytest.mark.skipif(not (MODELS / "emb.onnx").is_file() or not RECORDING.is_file() or shutil.which("ffmpeg") is None,
                    reason="화자 구분 모델 · 사람 녹음이 이 PC 에 없다")
def test_diarizing_does_not_freeze_other_threads(tmp_path):
    # sherpa-onnx 의 process 는 GIL 을 놓지 않아 호스트 전체가 멈췄다(10/27 검토: 82초 녹음에 9.87초) → 별도 프로세스로
    import threading
    import time

    wav = tmp_path / "01.wav"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", str(RECORDING), "-ac", "1", "-ar", "16000",
                    "-c:a", "pcm_s16le", str(wav)], check=True)
    diarizer = diarizer_from_env({"DIARIZE_MODELS": str(MODELS)})
    done = threading.Event()
    worker = threading.Thread(target=lambda: (diarizer(wav), done.set()))
    began, ticks = time.monotonic(), 0
    worker.start()
    while not done.is_set():
        time.sleep(0.01)
        ticks += 1
    worker.join()
    elapsed = time.monotonic() - began
    assert ticks >= elapsed / 0.01 * 0.5                              # 그동안 이 스레드가 절반 이상 돌았다


def test_broken_model_does_not_break_startup_and_call_fails_cleanly(tmp_path):
    from agent_host.diarize import DiarizeUnavailable

    (tmp_path / "sherpa-onnx-pyannote-segmentation-3-0").mkdir()
    (tmp_path / "sherpa-onnx-pyannote-segmentation-3-0" / "model.onnx").write_bytes(b"broken")
    (tmp_path / "emb.onnx").write_bytes(b"broken")
    diarizer = diarizer_from_env({"DIARIZE_MODELS": str(tmp_path)})     # 시작은 막지 않는다(검토 중요 2)
    wav = tmp_path / "x.wav"
    import wave
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(b"\0\0" * 16000)  # noqa: E702
    if diarizer is not None:
        with pytest.raises(DiarizeUnavailable):
            diarizer(wav)


def test_threshold_from_env_reaches_engine_process(tmp_path, monkeypatch):
    (tmp_path / "sherpa-onnx-pyannote-segmentation-3-0").mkdir()
    (tmp_path / "sherpa-onnx-pyannote-segmentation-3-0" / "model.onnx").write_bytes(b"x")
    (tmp_path / "emb.onnx").write_bytes(b"x")
    diarizer = diarizer_from_env({"DIARIZE_MODELS": str(tmp_path), "DIARIZE_THRESHOLD": "0.7"})
    assert diarizer.threshold == 0.7
    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"] = cmd
        return subprocess.CompletedProcess(cmd, 0, stdout="[[0.0, 1.0, 0]]", stderr="")

    monkeypatch.setattr("agent_host.diarize.subprocess.run", fake_run)
    assert diarizer(tmp_path / "x.wav")[0].speaker == 1
    assert "0.7" in seen["cmd"]
    assert diarizer_from_env({"DIARIZE_MODELS": str(tmp_path), "DIARIZE_THRESHOLD": "모름"}).threshold == 0.8
