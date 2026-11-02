"""회의 녹음 받아쓰기: 녹음 파일 하나 → 시각이 붙은 글.

설계: docs/superpowers/specs/2026-10-27-meeting-stt-design.md
- Whisper 는 한 번에 30초까지 듣는다. ffmpeg 로 16kHz 모노 wav 로 바꾸면서 쉼(무음)을 찾고, 30초 안쪽의 쉼에서 잘라
  조각마다 보낸다. 말하는 도중에 자르면 Whisper 가 잘린 끝말을 버려 문장이 빠진다(10/27 실측). 쉼이 없으면 30초에서 자른다.
- 엔진은 OpenAI 형식 받아쓰기 주소(`/audio/transcriptions`)면 무엇이든 된다(서버 vLLM Whisper · speaches · 유료 API).
- 파일이 어디서 왔는지(올린 파일 · 앱에서 직접 녹음)는 모른다. 호스트의 다른 코드에도 기대지 않는다.
"""

from __future__ import annotations

import io
import logging
import re
import subprocess
import tempfile
import threading
import time
import wave
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx

log = logging.getLogger(__name__)

AUDIO_EXT = {".m4a", ".mp3", ".wav", ".webm", ".ogg"}
CHUNK_SECONDS = 30
MIN_CHUNK = 10.0  # 쉼에서 자르더라도 이보다 짧은 조각은 만들지 않는다
SILENCE_DB = "-35dB"  # 이보다 작은 소리가
SILENCE_MIN = 0.3  # 이만큼(초) 이어지면 쉼으로 본다
_SILENCE = re.compile(r"silence_(start|end): (-?[0-9.]+)")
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
    speaker: int | None = None  # 화자 구분 번호(1부터). 화자 구분을 안 했거나 실패하면 None


@dataclass
class Transcript:
    segments: list[Segment]
    duration: float  # 녹음 길이(초)
    elapsed: float  # 받아쓰는 데 걸린 시간(초)
    engine: str
    diarized: bool | None = None  # 화자 구분: True 함 · False 하려다 실패 · None 하지 않음

    def text(self) -> str:
        """LLM 에 주는 글. 받아쓰지 못한 조각은 «확인 필요»로, 말이 없던 조각은 뺀다.
        화자가 있으면 «[mm:ss] 화자 N: 글», 앞 줄과 화자가 같으면 «화자 N:»을 붙이지 않는다."""
        lines = ["(화자 구분 없이 받아썼어요)"] if self.diarized is False else []
        last = None
        for seg in self.segments:
            if not seg.ok:
                lines.append(f"[{clock(seg.start)} ~ {clock(seg.end)}] (확인 필요: 받아쓰지 못함)")
                last = None
            elif seg.text.strip():
                who = f"화자 {seg.speaker}: " if seg.speaker is not None and seg.speaker != last else ""
                lines.append(f"[{clock(seg.start)}] {who}{seg.text.strip()}")
                last = seg.speaker
        return "\n".join(lines)

    def speakers(self) -> int:
        return len({s.speaker for s in self.segments if s.speaker is not None})

    def failed(self) -> int:
        return sum(not seg.ok for seg in self.segments)


def choose_cuts(duration: float, silences: list[tuple[float, float]], max_len: float = CHUNK_SECONDS,
                min_len: float = MIN_CHUNK) -> list[float]:
    """자를 자리(0 과 끝 포함). 조각마다 [시작+min_len, 시작+max_len] 안에서 가장 늦은 쉼을 고른다.
    쉼이 그 끝을 덮으면 끝에서, 아니면 쉼 가운데에서 자른다. 쉼이 없으면 max_len 에서 자른다."""
    cuts, start = [0], 0
    while duration - start > max_len:
        lo, hi = start + min_len, start + max_len
        points = [hi if s <= hi <= e else min(max((s + e) / 2, lo), hi) for s, e in silences if e >= lo and s <= hi]
        start = max(points) if points else hi
        cuts.append(start)
    cuts.append(duration)
    return cuts


MIN_TURN = 1.0  # 이보다 짧은 화자 구간은 앞 조각에 붙인다(맞장구 · 잡음)


def plan_chunks(duration: float, turns: list, silences: list[tuple[float, float]], max_len: float = CHUNK_SECONDS,
                ) -> list[tuple[float, float, int | None]]:
    """조각 계획 [(시작, 끝, 화자)]. 화자가 바뀌는 곳(두 구간 사이 가운데)에서 자르고, 같은 화자가 이어 말하면 합친다.
    max_len 을 넘는 조각은 그 안의 쉼으로 다시 자른다. 화자가 둘 미만이면 쉼 자르기(choose_cuts)로, 화자는 None."""
    turns = sorted(turns, key=lambda t: t.start)
    if len({t.speaker for t in turns}) < 2:
        cuts = choose_cuts(duration, silences, max_len)
        return [(a, b, None) for a, b in zip(cuts, cuts[1:])]
    groups: list[list] = []
    for t in turns:
        if groups and groups[-1][2] == t.speaker:
            groups[-1][1] = max(groups[-1][1], t.end)   # 같은 화자 구간이 앞 구간 안에 들어 있어도 끝을 줄이지 않는다
        else:
            groups.append([t.start, t.end, t.speaker])
    cuts = [0.0]
    for i in range(1, len(groups)):   # 겹친 말(pyannote)이면 가운데가 거꾸로 갈 수 있어 앞 자리보다 작아지지 않게
        cuts.append(min(max(round((groups[i - 1][1] + groups[i][0]) / 2, 2), cuts[-1]), duration))
    cuts.append(duration)
    spans: list[list] = []
    for (a, b), (_, _, who) in zip(zip(cuts, cuts[1:]), groups):
        if b <= a:
            continue   # 길이 0 구간(겹친 말에 묻힘)은 버린다
        if spans and (b - a < MIN_TURN or spans[-1][2] == who):
            spans[-1][1] = b   # 짧은 구간은 앞 조각에, 붙인 뒤 같은 화자가 이어지면 합친다
        else:
            spans.append([a, b, who])
    out = []
    for a, b, who in spans:
        if b - a <= max_len:
            out.append((a, b, who))
            continue
        inner = [(max(s, a) - a, min(e, b) - a) for s, e in silences if e > a and s < b]
        pieces = choose_cuts(b - a, inner, max_len)
        out += [(round(a + x, 2), round(a + y, 2), who) for x, y in zip(pieces, pieces[1:])]
    return out


def split(path: Path, workdir: Path, seconds: int = CHUNK_SECONDS, ffmpeg: str = "ffmpeg",
          diarizer=None) -> tuple[list[tuple[float, float, Path, int | None]], bool | None]:
    """녹음을 잘라 workdir 에 wav 로 둔다. ([(시작, 끝, 조각 경로, 화자)], 화자 구분 결과).
    diarizer 가 있으면 화자가 바뀌는 곳에서, 없거나 실패하면 쉼에서 seconds 초 이하로 자른다."""
    full = Path(workdir) / "full.wav"
    cmd = [ffmpeg, "-nostdin", "-hide_banner", "-nostats", "-i", str(path),
           "-af", f"silencedetect=noise={SILENCE_DB}:d={SILENCE_MIN}", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
           str(full)]
    try:
        done = subprocess.run(cmd, capture_output=True, timeout=600)
    except FileNotFoundError as e:
        raise TranscribeError("받아쓰기 준비 도구(ffmpeg)가 설치되지 않았어요") from e
    except subprocess.TimeoutExpired as e:
        raise TranscribeError(UNREADABLE) from e
    if done.returncode != 0 or not full.is_file():
        raise TranscribeError(UNREADABLE)
    try:
        with wave.open(str(full)) as w:
            rate, frames = w.getframerate(), w.getnframes()
            duration = frames / rate
            if not frames:
                raise TranscribeError(UNREADABLE)
            silences, opened = [], None
            for kind, value in _SILENCE.findall(done.stderr.decode("utf-8", "replace")):
                if kind == "start":
                    opened = max(float(value), 0.0)
                elif opened is not None:
                    silences.append((opened, float(value)))
                    opened = None
            if opened is not None:
                silences.append((opened, duration))
            turns, diarized = [], None
            if diarizer is not None:
                try:
                    turns, diarized = diarizer(full), True
                except Exception as e:   # 화자 구분이 안 돼도 받아쓰기는 계속한다(설계 «실패할 때»). 원인은 로그에
                    log.warning("화자 구분 실패 — 쉼에서 자른다: %s", e)
                    turns, diarized = [], False
            plan = plan_chunks(duration, turns, silences, seconds)
            chunks = []
            for i, (a, b, who) in enumerate(plan):
                w.setpos(int(a * rate))
                piece = Path(workdir) / f"c{i:04d}.wav"
                with wave.open(str(piece), "wb") as out:
                    out.setparams(w.getparams())
                    out.writeframes(w.readframes(int((b - a) * rate)))
                chunks.append((a, b, piece, who))
    except wave.Error as e:
        raise TranscribeError(UNREADABLE) from e
    full.unlink(missing_ok=True)
    return chunks, diarized


PROMPT_CHARS = 200  # Whisper 처음 문맥은 224 토큰까지라 글자로 넉넉히 자른다
TERMS = Path(__file__).parent.parent / "prompts" / "nodes" / "meeting" / "stt_terms.txt"   # 회의 정리 지시문과 같은 팀 용어 파일


def stt_prompt(names: list[str] = (), terms: Path = TERMS) -> str:
    """받아쓰기 처음 문맥: 구성원 이름 + 팀 용어(stt_terms.txt). 사람 이름 · 용어를 바르게 적게 돕는다."""
    words = [w.strip() for line in Path(terms).read_text(encoding="utf-8").splitlines()
             if line.strip() and not line.startswith("#") for w in line.split(",")] if Path(terms).is_file() else []
    # 쉼표로만 이은 목록을 주면 Whisper 가 그 모양을 따라 «를, 를, 를…»처럼 되풀이한다(10/27 실측) → 평범한 문장으로 준다
    who = ", ".join(dict.fromkeys(n for n in names if n))
    text = (f"{who} 님이 참석한 회의입니다. " if who else "") + (f"{', '.join(w for w in words if w)} 이야기를 했습니다." if words else "")
    return text[:PROMPT_CHARS].strip()


class SttClient:
    """OpenAI 형식 받아쓰기 주소에 조각 하나씩 보낸다."""

    def __init__(self, base_url: str, model: str, http: httpx.Client | None = None, api_key: str = ""):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self._http = http or httpx.Client(timeout=60)
        self._headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self.prompt_ok = True  # 엔진이 prompt 칸을 거절하면(4xx) 그 뒤로는 넣지 않는다
        self.log = None        # 호출 기록(call_log.ServiceLog, #187). 조각 하나에 한 줄, 녹음 · 받아쓴 글은 남기지 않는다

    def transcribe_chunk(self, wav: bytes, prompt: str = "") -> str:
        if self.log is None:
            return self._transcribe_chunk(wav, prompt)
        started = time.perf_counter()
        try:
            text = self._transcribe_chunk(wav, prompt)
        except Exception as e:
            self.log.record("audio/transcriptions", self.model, "stt", started, error=str(e) or type(e).__name__,
                            audio_sec=_seconds(wav))
            raise
        self.log.record("audio/transcriptions", self.model, "stt", started, audio_sec=_seconds(wav))
        return text

    def _transcribe_chunk(self, wav: bytes, prompt: str = "") -> str:
        data = {"model": self.model, "language": LANGUAGE, "response_format": "json"}
        if prompt and self.prompt_ok:
            data["prompt"] = prompt[:PROMPT_CHARS]
        try:
            r = self._http.post(f"{self.base_url}/audio/transcriptions", headers=self._headers, data=data,
                                files={"file": ("chunk.wav", wav, "audio/wav")})
        except (httpx.ConnectError, httpx.ConnectTimeout) as e:
            raise SttUnavailable(UNAVAILABLE) from e
        if "prompt" in data and r.status_code in (400, 422):
            self.prompt_ok = False
            return self._transcribe_chunk(wav)
        if r.status_code == 503:   # vLLM 이 모델을 올리는 중(약 1분)
            raise SttUnavailable(UNAVAILABLE)
        r.raise_for_status()
        return str(r.json().get("text", ""))


def _seconds(wav: bytes) -> float | None:
    """WAV 조각의 길이(초). 읽지 못하면 None."""
    try:
        with wave.open(io.BytesIO(wav), "rb") as w:
            return round(w.getnframes() / w.getframerate(), 2)
    except Exception:   # noqa: BLE001 — 길이를 못 재도 받아쓴 조각은 그대로 쓴다(리뷰 #190)
        return None


def transcribe(path: Path, client: SttClient, on_progress: Callable[[int, int], None] | None = None,
               stop: threading.Event | None = None, diarizer=None, prompt: str = "") -> Transcript:
    """녹음 하나를 받아쓴다. 조각 하나가 실패하면 그 조각만 «확인 필요», 서버가 꺼졌거나 전부 실패하면 오류.
    stop 이 켜지면(앱이 연결을 끊음) 다음 조각을 보내지 않고 멈춘다."""
    began = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="stt-") as work:
        chunks, diarized = split(Path(path), Path(work), diarizer=diarizer)
        segments = []
        for i, (start, end, f, who) in enumerate(chunks, 1):
            if stop is not None and stop.is_set():
                raise TranscribeError(STOPPED)
            try:
                segments.append(Segment(start, end, client.transcribe_chunk(f.read_bytes(), prompt), True, who))
            except SttUnavailable:
                raise
            except (httpx.HTTPError, ValueError):
                segments.append(Segment(start, end, "", False, who))
            if on_progress:
                on_progress(i, len(chunks))
    if all(not seg.ok for seg in segments):
        raise TranscribeError(ALL_FAILED)
    return Transcript(segments, chunks[-1][1], time.monotonic() - began, client.model, diarized)


def stt_from_env(env) -> SttClient | None:
    """호스트 설정: STT_BASE_URL 이 있으면 그 엔진을 쓴다(서버 호스트는 compose 가 http://stt:8000/v1 을 넣는다)."""
    base = (env.get("STT_BASE_URL") or "").strip()
    if not base:
        return None
    return SttClient(base, env.get("STT_MODEL") or "openai/whisper-large-v3-turbo", api_key=env.get("STT_API_KEY") or "")
