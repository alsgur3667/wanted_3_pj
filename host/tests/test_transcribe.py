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
    chunks = split(tone(tmp_path, 65), work)
    assert [round(start) for start, _, _ in chunks] == [0, 30, 60]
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
