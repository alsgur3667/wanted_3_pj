"""회의 녹음 받아쓰기: 녹음 파일 하나 → 시각이 붙은 글.

설계: docs/superpowers/specs/2026-10-27-meeting-stt-design.md
- Whisper 는 한 번에 30초까지 듣는다. ffmpeg 로 30초씩 잘라(16kHz 모노 wav) 조각마다 보내고, 조각 시작 시각을 붙인다.
- 엔진은 OpenAI 형식 받아쓰기 주소(`/audio/transcriptions`)면 무엇이든 된다(서버 vLLM Whisper · speaches · 유료 API).
- 파일이 어디서 왔는지(올린 파일 · 앱에서 직접 녹음)는 모른다. 호스트의 다른 코드에도 기대지 않는다.
"""

from __future__ import annotations

import subprocess
import tempfile
import threading
import time
import wave
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx

AUDIO_EXT = {".m4a", ".mp3", ".wav", ".webm", ".ogg"}
CHUNK_SECONDS = 30
LANGUAGE = "ko"

UNREADABLE = "이 녹음 파일을 읽지 못했어요(m4a · mp3 · wav · webm · ogg 만 됩니다)"
UNAVAILABLE = "받아쓰기 서버가 꺼져 있어요. 켠 뒤 다시 보내 주세요"
ALL_FAILED = "받아쓰기에 실패했어요"
STOPPED = "받아쓰기를 멈췄어요"


class TranscribeError(Exception):
    """받아쓰지 못했다. 메시지는 사용자에게 그대로 보인다."""


class SttUnavailable(TranscribeError):
    """STT 서버에 닿지 않는다(꺼짐 · 주소 없음). 켠 뒤 다시 보내면 된다."""


def clock(seconds: float) -> str:
    s = int(seconds)
    h, m, s = s // 3600, s % 3600 // 60, s % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


@dataclass
class Segment:
    start: float
    end: float
    text: str
    ok: bool


@dataclass
class Transcript:
    segments: list[Segment]
    duration: float  # 녹음 길이(초)
    elapsed: float  # 받아쓰는 데 걸린 시간(초)
    engine: str

    def text(self) -> str:
        """LLM 에 주는 글. 받아쓰지 못한 조각은 «확인 필요»로, 말이 없던 조각은 뺀다."""
        lines = []
        for seg in self.segments:
            if not seg.ok:
                lines.append(f"[{clock(seg.start)} ~ {clock(seg.end)}] (확인 필요: 받아쓰지 못함)")
            elif seg.text.strip():
                lines.append(f"[{clock(seg.start)}] {seg.text.strip()}")
        return "\n".join(lines)

    def failed(self) -> int:
        return sum(not seg.ok for seg in self.segments)


def split(path: Path, workdir: Path, seconds: int = CHUNK_SECONDS, ffmpeg: str = "ffmpeg") -> list[tuple[float, float, Path]]:
    """녹음을 seconds 초씩 잘라 workdir 에 wav 로 둔다. [(시작, 끝, 조각 경로)]."""
    cmd = [ffmpeg, "-nostdin", "-v", "error", "-i", str(path), "-ac", "1", "-ar", "16000",
           "-f", "segment", "-segment_time", str(seconds), "-c:a", "pcm_s16le", str(Path(workdir) / "c%04d.wav")]
    try:
        done = subprocess.run(cmd, capture_output=True, timeout=600)
    except FileNotFoundError as e:
        raise TranscribeError("받아쓰기 준비 도구(ffmpeg)가 설치되지 않았어요") from e
    files = sorted(Path(workdir).glob("c*.wav"))
    if done.returncode != 0 or not files:
        raise TranscribeError(UNREADABLE)
    chunks, start = [], 0.0
    for f in files:
        with wave.open(str(f)) as w:
            length = w.getnframes() / w.getframerate()
        chunks.append((start, start + length, f))
        start += length
    return chunks


class SttClient:
    """OpenAI 형식 받아쓰기 주소에 조각 하나씩 보낸다."""

    def __init__(self, base_url: str, model: str, http: httpx.Client | None = None, api_key: str = ""):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self._http = http or httpx.Client(timeout=60)
        self._headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}

    def transcribe_chunk(self, wav: bytes) -> str:
        try:
            r = self._http.post(f"{self.base_url}/audio/transcriptions", headers=self._headers,
                                data={"model": self.model, "language": LANGUAGE, "response_format": "json"},
                                files={"file": ("chunk.wav", wav, "audio/wav")})
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            raise SttUnavailable(UNAVAILABLE) from e
        if r.status_code == 503:   # vLLM 이 모델을 올리는 중(약 1분)
            raise SttUnavailable(UNAVAILABLE)
        r.raise_for_status()
        return str(r.json().get("text", ""))


def transcribe(path: Path, client: SttClient, on_progress: Callable[[int, int], None] | None = None,
               stop: threading.Event | None = None) -> Transcript:
    """녹음 하나를 받아쓴다. 조각 하나가 실패하면 그 조각만 «확인 필요», 서버가 꺼졌거나 전부 실패하면 오류.
    stop 이 켜지면(앱이 연결을 끊음) 다음 조각을 보내지 않고 멈춘다."""
    began = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="stt-") as work:
        chunks = split(Path(path), Path(work))
        segments = []
        for i, (start, end, f) in enumerate(chunks, 1):
            if stop is not None and stop.is_set():
                raise TranscribeError(STOPPED)
            try:
                segments.append(Segment(start, end, client.transcribe_chunk(f.read_bytes()), True))
            except SttUnavailable:
                raise
            except (httpx.HTTPError, ValueError):
                segments.append(Segment(start, end, "", False))
            if on_progress:
                on_progress(i, len(chunks))
    if all(not seg.ok for seg in segments):
        raise TranscribeError(ALL_FAILED)
    return Transcript(segments, chunks[-1][1], time.monotonic() - began, client.model)


def stt_from_env(env) -> SttClient | None:
    """호스트 설정: STT_BASE_URL 이 있으면 그 엔진을 쓴다(서버 호스트는 compose 가 http://stt:8000/v1 을 넣는다)."""
    base = (env.get("STT_BASE_URL") or "").strip()
    if not base:
        return None
    return SttClient(base, env.get("STT_MODEL") or "openai/whisper-large-v3-turbo", api_key=env.get("STT_API_KEY") or "")
