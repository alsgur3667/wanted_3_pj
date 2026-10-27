"""받아쓰기 모듈 시험. 소리는 ffmpeg 로 그 자리에서 만들고, STT 서버는 httpx 가짜로 대신한다."""

import shutil
import subprocess

import httpx
import pytest

from agent_host.transcribe import (
    SttClient,
    SttUnavailable,
    TranscribeError,
    clock,
    split,
    transcribe,
)

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg 가 없다")


def tone(tmp_path, seconds: float, name: str = "meeting.m4a"):
    path = tmp_path / name
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
                    str(path)], check=True)
    return path


def fake_stt(replies):
    """replies: 조각마다 돌려줄 것(dict 는 200 JSON, int 는 그 상태 코드, 예외 클래스는 던짐)."""
    calls = []

    def handler(request: httpx.Request):
        calls.append(request)
        reply = replies[min(len(calls), len(replies)) - 1]
        if isinstance(reply, type) and issubclass(reply, Exception):
            raise reply("연결 거부", request=request)
        if isinstance(reply, int):
            return httpx.Response(reply, json={"error": "boom"})
        return httpx.Response(200, json=reply)

    client = SttClient("http://stt:8000/v1", "openai/whisper-large-v3-turbo",
                       http=httpx.Client(transport=httpx.MockTransport(handler)))
    return client, calls


@needs_ffmpeg
def test_split_makes_30s_chunks_with_offsets(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    chunks, _ = split(tone(tmp_path, 65), work)
    assert [round(c[0]) for c in chunks] == [0, 30, 60]
    assert chunks[-1][1] == pytest.approx(65, abs=0.1)


@needs_ffmpeg
def test_split_rejects_broken_file(tmp_path):
    broken = tmp_path / "broken.m4a"
    broken.write_text("녹음이 아니다", encoding="utf-8")
    work = tmp_path / "work"
    work.mkdir()
    with pytest.raises(TranscribeError, match=r"이 녹음 파일을 읽지 못했어요\(m4a · mp3 · wav · webm · ogg 만 됩니다\)"):
        split(broken, work)


@needs_ffmpeg
def test_transcribe_joins_with_clock(tmp_path):
    client, _ = fake_stt([{"text": "가"}, {"text": "나"}, {"text": "다"}])
    progress = []
    result = transcribe(tone(tmp_path, 65), client, on_progress=lambda done, total: progress.append((done, total)))
    assert result.text() == "[00:00] 가\n[00:30] 나\n[01:00] 다"
    assert progress == [(1, 3), (2, 3), (3, 3)]
    assert result.engine == "openai/whisper-large-v3-turbo"
    assert result.duration == pytest.approx(65, abs=0.1)


@needs_ffmpeg
def test_partial_failure_marks_check_needed(tmp_path):
    client, _ = fake_stt([{"text": "가"}, 500, {"text": "다"}])
    result = transcribe(tone(tmp_path, 65), client)
    assert result.segments[1].ok is False
    assert result.text().splitlines()[1] == "[00:30 ~ 01:00] (확인 필요: 받아쓰지 못함)"
    assert result.failed() == 1


@needs_ffmpeg
def test_all_failed_raises(tmp_path):
    client, _ = fake_stt([500])
    with pytest.raises(TranscribeError, match="받아쓰기에 실패했어요"):
        transcribe(tone(tmp_path, 65), client)


@needs_ffmpeg
def test_connection_refused_is_unavailable(tmp_path):
    client, calls = fake_stt([httpx.ConnectError])
    with pytest.raises(SttUnavailable, match="받아쓰기 서버가 꺼져 있어요. 켠 뒤 다시 보내 주세요"):
        transcribe(tone(tmp_path, 65), client)
    assert len(calls) == 1


@needs_ffmpeg
def test_empty_short_chunk_is_skipped(tmp_path):
    client, _ = fake_stt([{"text": "가"}, {"text": "나"}, {"text": ""}])
    result = transcribe(tone(tmp_path, 61), client)
    assert result.segments[2].ok is True and result.segments[2].text == ""
    assert result.text() == "[00:00] 가\n[00:30] 나"
    assert result.failed() == 0


def test_request_shape():
    client, calls = fake_stt([{"text": "가"}])
    assert client.transcribe_chunk(b"RIFF....") == "가"
    request = calls[0]
    assert request.method == "POST" and str(request.url) == "http://stt:8000/v1/audio/transcriptions"
    body = request.read().decode("utf-8", "replace")
    for field in ('name="model"', "openai/whisper-large-v3-turbo", 'name="language"', 'name="response_format"',
                  'name="file"'):
        assert field in body
    assert "\r\nko\r\n" in body and "\r\njson\r\n" in body


def test_clock_formats_hours():
    assert clock(3810) == "1:03:30"
    assert clock(210) == "03:30"


def test_stt_from_env():
    from agent_host.transcribe import stt_from_env

    assert stt_from_env({}) is None
    client = stt_from_env({"STT_BASE_URL": "http://stt:8000/v1/", "STT_MODEL": "m"})
    assert client.base_url == "http://stt:8000/v1" and client.model == "m"
    assert stt_from_env({"STT_BASE_URL": "http://x/v1"}).model == "openai/whisper-large-v3-turbo"


@needs_ffmpeg
def test_stop_event_halts_between_chunks(tmp_path):
    import threading

    client, calls = fake_stt([{"text": "가"}])
    stop = threading.Event()
    with pytest.raises(TranscribeError, match="멈췄"):
        transcribe(tone(tmp_path, 65), client, on_progress=lambda done, total: stop.set(), stop=stop)
    assert len(calls) == 1


def test_503_while_model_loads_is_unavailable():
    client, _ = fake_stt([503])
    with pytest.raises(SttUnavailable):
        client.transcribe_chunk(b"RIFF")


# ---------- 말이 끊긴 곳에서 자르기(10/27 경계에서 문장이 빠짐) ----------

def test_choose_cuts_prefers_silence():
    from agent_host.transcribe import choose_cuts

    assert choose_cuts(65, [(27, 28), (50, 51)]) == [0, 27.5, 50.5, 65]


def test_choose_cuts_falls_back_to_30s_without_silence():
    from agent_host.transcribe import choose_cuts

    assert choose_cuts(65, []) == [0, 30, 60, 65]
    assert choose_cuts(20, [(5, 6)]) == [0, 20]


def test_choose_cuts_ignores_too_early_silence_and_clips_long_silence():
    from agent_host.transcribe import choose_cuts

    assert choose_cuts(65, [(3, 4)]) == [0, 30, 60, 65]               # 10초도 안 된 조각은 만들지 않는다
    assert choose_cuts(85, [(0, 85)]) == [0, 30, 60, 85]              # 통째로 조용하면 30초씩


@needs_ffmpeg
def test_split_cuts_at_pause(tmp_path):
    path = tmp_path / "pause.wav"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-f", "lavfi", "-i",
                    "aevalsrc=if(between(t\,25\,27)\,0\,0.5*sin(2*PI*440*t)):d=47:s=16000", str(path)], check=True)
    work = tmp_path / "work"
    work.mkdir()
    chunks, _ = split(path, work)
    assert len(chunks) == 2
    assert 25 <= chunks[1][0] <= 27                                   # 25 ~ 27초의 쉼에서 자른다
    assert chunks[-1][1] == pytest.approx(47, abs=0.1)


# ---------- 화자 경계에서 자르기(품질 설계 2절) ----------

from agent_host.diarize import Turn  # noqa: E402


def test_plan_chunks_cuts_at_turns_and_merges_same_speaker():
    from agent_host.transcribe import plan_chunks

    turns = [Turn(0, 10, 1), Turn(10.5, 20, 1), Turn(20, 28, 2)]
    assert plan_chunks(28, turns, []) == [(0, 20, 1), (20, 28, 2)]


def test_plan_chunks_splits_long_monologue():
    from agent_host.transcribe import plan_chunks

    silences = [(s - 0.5, s + 0.5) for s in range(25, 180, 25)]
    chunks = plan_chunks(190, [Turn(0, 180, 1), Turn(180.5, 190, 2)], silences)
    assert all(b - a <= 30 for a, b, _ in chunks)
    assert {s for a, b, s in chunks if b <= 180} == {1} and chunks[-1][2] == 2


def test_plan_chunks_attaches_short_turn():
    from agent_host.transcribe import plan_chunks

    chunks = plan_chunks(30, [Turn(0, 10, 1), Turn(10.2, 10.8, 2), Turn(11, 20, 1), Turn(20.5, 30, 2)], [])
    assert [s for _, _, s in chunks] == [1, 2] and chunks[0][1] > 20


def test_one_speaker_or_none_falls_back_to_silence_cuts():
    from agent_host.transcribe import choose_cuts, plan_chunks

    expected = [(a, b, None) for a, b in zip(choose_cuts(65, []), choose_cuts(65, [])[1:])]
    assert plan_chunks(65, [], []) == expected
    assert plan_chunks(65, [Turn(0, 65, 1)], []) == expected


def test_text_labels_speaker_changes_only():
    from agent_host.transcribe import Segment, Transcript

    t = Transcript([Segment(0, 20, "가", True, 1), Segment(20, 25, "나", True, 2), Segment(25, 30, "다", True, 2)],
                   30, 1, "m", diarized=True)
    assert t.text() == "[00:00] 화자 1: 가\n[00:20] 화자 2: 나\n[00:25] 다"
    assert t.speakers() == 2


@needs_ffmpeg
def test_diarizer_used_and_error_falls_back(tmp_path):
    client, _ = fake_stt([{"text": "가"}, {"text": "나"}])
    two = lambda wav: [Turn(0, 20, 1), Turn(20.5, 40, 2)]   # noqa: E731
    result = transcribe(tone(tmp_path, 40), client, diarizer=two)
    assert [s.speaker for s in result.segments] == [1, 2] and result.diarized is True

    def broken(wav):
        raise RuntimeError("모델 오류")

    client, _ = fake_stt([{"text": "가"}, {"text": "나"}])
    result = transcribe(tone(tmp_path, 40, "b.m4a"), client, diarizer=broken)
    assert all(s.speaker is None for s in result.segments) and result.diarized is False
    assert result.text().startswith("(화자 구분 없이 받아썼어요)")


# ---------- 용어 문맥(prompt, 품질 설계 4절) ----------

def test_prompt_sent_and_capped():
    client, calls = fake_stt([{"text": "가"}])
    client.transcribe_chunk(b"RIFF", prompt="이슈, PR, 운영체제, " + "가" * 300)
    body = calls[0].read().decode("utf-8", "replace")
    assert 'name="prompt"' in body and "이슈, PR, 운영체제" in body
    sent = body.split('name="prompt"', 1)[1].split("\r\n\r\n", 1)[1].split("\r\n--", 1)[0]
    assert len(sent) <= 200


def test_prompt_rejected_then_dropped():
    client, calls = fake_stt([400, {"text": "가"}, {"text": "나"}])
    assert client.transcribe_chunk(b"RIFF", prompt="이슈") == "가"            # 거절되면 prompt 없이 다시
    assert client.transcribe_chunk(b"RIFF", prompt="이슈") == "나"
    bodies = [c.read().decode("utf-8", "replace") for c in calls]
    assert 'name="prompt"' in bodies[0] and all('name="prompt"' not in b for b in bodies[1:])


def test_terms_file_has_team_words():
    from agent_host.transcribe import stt_prompt

    p = stt_prompt(["지수", "현우"])
    assert p.startswith("지수, 현우") and "이슈" in p and "PR" in p and len(p) <= 200


def test_plan_chunks_overlapping_turns_stay_ordered_and_short():
    # pyannote 는 겹친 말을 낸다. 자르는 자리가 거꾸로 가면 음수 길이 조각 → 파일 끝까지 읽혔다(10/27 검토)
    from agent_host.transcribe import plan_chunks

    chunks = plan_chunks(80, [Turn(0, 50, 1), Turn(10, 60, 2), Turn(11, 12, 3), Turn(13, 80, 4)], [])
    assert all(b > a for a, b, _ in chunks) and all(b - a <= 30.01 for a, b, _ in chunks)
    assert all(chunks[i][1] == chunks[i + 1][0] for i in range(len(chunks) - 1)) and chunks[-1][1] == 80


def test_plan_chunks_nested_same_speaker_does_not_shrink():
    from agent_host.transcribe import plan_chunks

    chunks = plan_chunks(30, [Turn(0, 10, 1), Turn(2, 5, 1), Turn(10.5, 30, 2)], [])
    assert chunks[0][2] == 1 and chunks[0][1] >= 10


@needs_ffmpeg
def test_diarizer_error_is_logged(tmp_path, caplog):
    def broken(wav):
        raise RuntimeError("numpy 없음")

    client, _ = fake_stt([{"text": "가"}, {"text": "나"}])
    with caplog.at_level("WARNING"):
        transcribe(tone(tmp_path, 40), client, diarizer=broken)
    assert "numpy 없음" in caplog.text
