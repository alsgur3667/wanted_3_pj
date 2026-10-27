"""scripts/compare_stt.py 시험 — 엔진은 httpx 가짜, 소리는 ffmpeg 로 그 자리에서 만든다."""

import json
import shutil
import subprocess
import sys

import pytest

import compare_stt as cs

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg 가 없다")


def fake_client_for(text="쿠폰은 한 장만"):
    import httpx

    sys.path.insert(0, str(cs.HOST))
    from agent_host.transcribe import SttClient

    def make(engine):
        handler = lambda request: httpx.Response(200, json={"text": text})   # noqa: E731
        return SttClient(engine["base_url"], engine["model"], http=httpx.Client(transport=httpx.MockTransport(handler)))
    return make


ENGINES = [{"name": "turbo", "base_url": "http://127.0.0.1:8230/v1", "model": "openai/whisper-large-v3-turbo"}]


def audio_dir(tmp_path, seconds=20, name="01-coupon.m4a", ref="쿠폰은 한 장만"):
    folder = tmp_path / "stt"
    folder.mkdir()
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
                    str(folder / name)], check=True)
    if ref is not None:
        (folder / name.replace(".m4a", ".ref.txt")).write_text(ref, encoding="utf-8")
    return folder


def test_cer_ignores_spaces_and_punct():
    assert cs.cer("쿠폰은 한 장만.", "쿠폰은한장만") == 0.0
    assert cs.cer("가나다라", "가나다") == 0.25
    assert cs.cer("가나다라", "가나바라") == 0.25


@needs_ffmpeg
def test_run_writes_new_files_each_time(tmp_path):
    data = cs.run(ENGINES, audio_dir(tmp_path), client_for=fake_client_for())
    out = tmp_path / "results"
    first = cs.write_results(data, out)
    before = first["json"].read_text(encoding="utf-8")
    second = cs.write_results(data, out)
    assert first["json"] != second["json"] and first["md"] != second["md"]
    assert first["json"].read_text(encoding="utf-8") == before            # 앞 결과를 덮어쓰지 않는다
    assert len(list(out.glob("stt-*.json"))) == 2


@needs_ffmpeg
def test_result_header_has_conditions(tmp_path):
    data = cs.run(ENGINES, audio_dir(tmp_path), gpu_note="GPU 1 3.9GB", client_for=fake_client_for())
    [row] = data["runs"]
    assert row["engine"] == "turbo" and row["audio"] == "01-coupon.m4a" and row["cer"] == 0.0
    assert row["duration"] == pytest.approx(20, abs=0.2) and row["rtf"] >= 0 and row["failed"] == 0
    md = cs.to_md(data)
    for words in ("turbo", "openai/whisper-large-v3-turbo", "01-coupon.m4a", "00:20", data["meta"]["commit"],
                  "GPU 1 3.9GB"):
        assert words in md
    assert json.loads(json.dumps(data))["meta"]["engines"][0]["name"] == "turbo"   # json 으로 그대로 남는다


@needs_ffmpeg
def test_audio_without_ref_skips_cer(tmp_path):
    folder = audio_dir(tmp_path, name="99-free.m4a", ref=None)
    [row] = cs.run(ENGINES, folder, client_for=fake_client_for())["runs"]
    assert row["cer"] is None and row["segments"]


def test_ref_found_in_meetings_folder(tmp_path):
    local = tmp_path / "stt"
    local.mkdir()
    (local / "01-coupon.m4a").write_bytes(b"")
    meetings = tmp_path / "meetings"
    meetings.mkdir()
    (meetings / "01-coupon.ref.txt").write_text("대본 정답", encoding="utf-8")
    assert cs.find_ref(local / "01-coupon.m4a", meetings) == "대본 정답"
    (local / "01-coupon.ref.txt").write_text("녹음에 맞춘 정답", encoding="utf-8")
    assert cs.find_ref(local / "01-coupon.m4a", meetings) == "녹음에 맞춘 정답"
    assert cs.find_ref(local / "02-none.m4a", meetings) is None


def test_engines_file_lists_four_candidates():
    names = [e["name"] for e in cs.load_engines(cs.ROOT / "docs" / "tests" / "stt" / "engines.yaml")]
    assert names == ["turbo", "large-v3", "faster-whisper", "openai"]


def test_speaker_acc_matches_lines_to_speakers():
    ref = [("지수", "오늘은 쿠폰 건만 빠르게 정리할게요"), ("현우", "네 저도 봤어요 쿠폰을 두 장"),
           ("지수", "마이너스요 그럼 결제가 되는 거예요"), ("현우", "결제 단계에서 막히긴 해요")]
    segs = [{"speaker": 1, "text": "오늘은 쿠폰 건만 빠르게 정리할게요"}, {"speaker": 2, "text": "네, 저도 봤어요. 쿠폰을 2장"},
            {"speaker": 1, "text": "마이너스요? 그럼 결제가 되는 거예요?"}, {"speaker": 2, "text": "결제 단계에서 막히긴 해요."}]
    assert cs.speaker_acc(ref, segs) == 1.0
    swapped = [{**s, "speaker": 3 - s["speaker"]} for s in segs]
    assert cs.speaker_acc(ref, swapped) == 1.0                        # 번호가 바뀌어도 짝을 찾아 잇는다
    one_wrong = [*segs[:3], {**segs[3], "speaker": 1}]
    assert cs.speaker_acc(ref, one_wrong) == 0.75
    assert cs.speaker_acc(ref, [{**s, "speaker": None} for s in segs]) is None


def test_speaker_ref_files_exist():
    for name in ("01-coupon", "02-release-delay", "03-design-review", "04-standup", "05-undecided"):
        lines = cs.load_speakers(name)
        assert len(lines) >= 10 and all(who and text for who, text in lines)
