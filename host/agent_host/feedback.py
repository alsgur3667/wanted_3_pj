"""앱 «의견 보내기»(11/16 설계 «공유용 배포본»): 의견 · 진단 정보 · 호스트 기록 끝부분을 zip 하나로 묶는다.

가림은 보장이 아니라 최선이다. 사용자 폴더 경로는 `~` 로 바꾸고, 토큰 모양 값은 jobs.records.default_masker 로 가리고,
접속 기록 줄의 쿼리 문자열(`?` 뒤)은 지운다. 앱은 저장 전에 /feedback/preview 로 담길 글을 그대로 보인다.
"""

from __future__ import annotations

import json
import os
import platform
import re
import subprocess
import sys
import zipfile
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from agent_host.jobs.records import default_masker, path_spellings

LOG_LINES = 300
NO_LOG = "(호스트 기록 파일을 찾지 못했어요)"
QUERY = re.compile(r'("(?:GET|POST|PUT|DELETE|PATCH|HEAD|OPTIONS) [^ ?"]+)\?.*?(?= HTTP/)')     # 쿼리에 빈칸이 있어도 HTTP/ 앞까지 지운다
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
Run = Callable[[list[str]], subprocess.CompletedProcess]


def _run(cmd: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20, creationflags=NO_WINDOW)


def mask_log(lines: list[str], home: Path | None = None) -> list[str]:
    home = Path(home) if home is not None else Path.home()
    masker = default_masker(home)
    spellings = sorted(path_spellings(home), key=len, reverse=True)     # 긴 표기(겹친 역슬래시)부터 바꾼다
    out = []
    for line in lines:
        for s in spellings:
            line = re.sub(re.escape(s), "~", line, flags=re.IGNORECASE)
        out.append(masker.clean(QUERY.sub(r"\1", line)))
    return out


def _tool(cmd: list[str], run: Run) -> str:
    try:
        done = run(cmd)
    except (OSError, subprocess.SubprocessError):
        return "없음"
    text = ((done.stdout or "") + (done.stderr or "")).strip().splitlines()
    return (text[0] if text else "") if done.returncode == 0 else f"있음 · 오류: {(text[0] if text else '')[:120]}"


def diagnostics(app_version: str, cli: Callable[[], dict], run: Run | None = None) -> dict:
    run = run or _run
    try:
        claude = cli()
    except Exception as e:  # noqa: BLE001 — 진단은 어떤 경우에도 끝나야 한다
        claude = {"error": str(e)[:200]}
    gh = _tool(["gh", "auth", "status"], run)
    return {"app_version": app_version, "windows": _windows(), "python": platform.python_version(), "claude_cli": claude,
            "git": _tool(["git", "--version"], run), "gh": gh if gh == "없음" else ("로그인됨" if not gh.startswith("있음 · 오류") else gh),
            "host": os.environ.get("AGENT_HOST_PORT") or "8765", "at": datetime.now().isoformat(timespec="seconds")}


TAIL_BYTES = 256 * 1024     # 300줄을 넉넉히 덮는 크기. 오래 켜 둔 호스트의 큰 기록을 통째로 읽지 않는다


def _read_tail(path: Path) -> list[str]:
    with Path(path).open("rb") as f:
        f.seek(0, 2)
        size = f.tell()
        f.seek(max(0, size - TAIL_BYTES))
        lines = f.read().decode("utf-8", errors="replace").splitlines()
    return lines[1:] if size > TAIL_BYTES else lines     # 잘린 첫 줄은 버린다


def _windows() -> str:
    """platform.platform() 은 Python 3.11 에서 Windows 11 도 Windows-10 으로 적는다. 빌드 번호 22000 부터 11 이다."""
    version = platform.version()
    try:
        build = int(version.split(".")[-1])
    except ValueError:
        return platform.platform()
    return f"Windows {'11' if build >= 22000 else platform.release()} ({version})" if platform.system() == "Windows" else platform.platform()


def _log_tail(path: Path | None, home: Path | None) -> str:
    try:
        lines = _read_tail(Path(path)) if path else None
    except OSError:
        lines = None
    if lines is None:
        return NO_LOG
    return "\n".join(mask_log(lines[-LOG_LINES:], home))


def bundle_files(text: str, app_version: str, include_log: bool, log_path: Path | None, home: Path | None = None,
                 cli: Callable[[], dict] = dict, run: Run | None = None) -> dict[str, str]:
    files = {"의견.txt": text, "진단.json": json.dumps(diagnostics(app_version, cli, run), ensure_ascii=False, indent=2)}
    if include_log:
        files["호스트기록.txt"] = _log_tail(log_path, home)
    return files


def save_zip(files: dict[str, str], dest: Path, stamp: str | None = None) -> Path:
    """같은 이름이 있으면 덮지 않고 뒤에 번호를 붙인다."""
    stamp = stamp or datetime.now().strftime("%Y%m%d-%H%M%S")
    target = Path(dest) / f"AIAgency-의견-{stamp}.zip"
    n = 1
    while target.exists():
        n += 1
        target = Path(dest) / f"AIAgency-의견-{stamp}-{n}.zip"
    with zipfile.ZipFile(target, "x", compression=zipfile.ZIP_DEFLATED) as z:
        for name, body in files.items():
            z.writestr(name, body)
    return target


class FeedbackBody(BaseModel):
    text: str = ""
    app_version: str = ""
    include_log: bool = True
    dest: str | None = None


def attach(app: FastAPI, cli: Callable[[], dict]) -> None:
    def files_of(body: FeedbackBody) -> dict[str, str]:
        log = os.environ.get("AGENT_HOST_LOG")
        return bundle_files(body.text, body.app_version, body.include_log, Path(log) if log else None, cli=cli)

    @app.post("/feedback/preview")
    async def preview(body: FeedbackBody):
        return {"files": await run_in_threadpool(files_of, body)}

    @app.post("/feedback/bundle")
    async def bundle(body: FeedbackBody):
        dest = Path(body.dest or "")
        if not body.dest or not dest.is_dir():
            raise HTTPException(422, "저장할 폴더가 없어요. 폴더를 다시 골라 주세요")
        files = await run_in_threadpool(files_of, body)
        try:
            path = await run_in_threadpool(save_zip, files, dest)
        except OSError as e:
            raise HTTPException(422, f"이 폴더에 저장하지 못했어요: {e}") from e
        return {"path": str(path)}
