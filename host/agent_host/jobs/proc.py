"""모든 바깥 명령의 공통 실행. 사람 없이 도는 동안 어디서도 영영 멈추지 않게 한다.

`subprocess.run(timeout=)` 은 Windows 에서 손자가 파이프를 쥐면 시간 초과 뒤에도 돌아오지 않는다. 출력을 파일로 받고 나무째 끝낸다.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from agent_host.cli_llm import _kill_tree

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
ENV_KEEP = ("PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "TEMP", "TMP", "USERPROFILE", "USERNAME",
            "HOMEDRIVE", "HOMEPATH", "HOME", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)",
            "NUMBER_OF_PROCESSORS", "PROCESSOR_ARCHITECTURE", "OS", "LANG", "PYTHONUTF8")


@dataclass(frozen=True)
class CmdResult:
    rc: int
    out: str = ""
    err: str = ""
    timed_out: bool = False


def safe_env(source: Mapping[str, str] | None = None, keep: Sequence[str] = (), **extra: str) -> dict[str, str]:
    """허용 목록의 환경만 남긴다. 호스트의 토큰 · 키가 작업자 코드로 넘어가지 않게 한다."""
    source = dict(os.environ if source is None else source)
    upper = {k.upper(): k for k in source}
    env = {upper[k]: source[upper[k]] for k in (*ENV_KEEP, *(k.upper() for k in keep)) if k in upper}
    return {**env, **extra}


def git_env() -> dict[str, str]:
    """호스트가 부르는 git 의 환경. 작업자가 공유 .git 에 심은 훅과 fsmonitor 가 본인 권한으로 돌지 않게 한다."""
    return safe_env(GIT_TERMINAL_PROMPT="0", SSH_ASKPASS="", GCM_INTERACTIVE="never", GIT_CONFIG_COUNT="2",
                    GIT_CONFIG_KEY_0="core.hooksPath", GIT_CONFIG_VALUE_0=os.devnull, GIT_CONFIG_KEY_1="core.fsmonitor", GIT_CONFIG_VALUE_1="false")


def run_cmd(args: Sequence[str], cwd: Path | str | None = None, timeout: float = 120, env: Mapping[str, str] | None = None) -> CmdResult:
    """명령을 실행해 결과를 돌려준다. 예외를 내지 않는다. 시간이 다 되면 프로세스 나무를 끝낸다."""
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        try:
            proc = subprocess.Popen(list(args), cwd=cwd, env=dict(env) if env is not None else None, stdin=subprocess.DEVNULL,
                                    stdout=out, stderr=err, creationflags=NO_WINDOW)
        except OSError as e:
            return CmdResult(-1, err=str(e))
        timed_out = False
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_tree(proc)
        out.seek(0)
        err.seek(0)
        return CmdResult(proc.returncode if proc.returncode is not None else -1, out.read().decode("utf-8", "replace"),
                         err.read().decode("utf-8", "replace"), timed_out)
