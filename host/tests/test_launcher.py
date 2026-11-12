"""파일 하나로 켜기: start_app.bat 이 파일 상황을 보고 무엇을 할지 판단한다."""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows 실행 파일을 다룬다")

ROOT = Path(__file__).resolve().parent.parent.parent
CHECK = ROOT / "scripts" / "launcher_check.ps1"
EXE = Path("app/build/windows/x64/runner/Release/agent_desktop.exe")
PYTHON = Path("host/.venv/Scripts/python.exe")
MARK = Path("host/.venv/.requirements-installed")


def _put(root: Path, rel: Path | str, age: float = 0) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("x", encoding="utf-8")
    stamp = time.time() - age
    os.utime(path, (stamp, stamp))
    return path


def _ready(root: Path) -> None:
    """다 준비된 폴더: 원본이 가장 오래되었다."""
    _put(root, "host/requirements.txt", age=500)
    _put(root, "app/pubspec.yaml", age=500)
    _put(root, "app/lib/main.dart", age=500)
    _put(root, PYTHON, age=400)
    _put(root, MARK, age=300)
    _put(root, EXE, age=200)


def _check(root: Path, flutter: str = "yes") -> list[str]:
    done = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(CHECK), "-Root", str(root), "-Flutter", flutter],
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    return done.stdout.split()


def test_다_준비되면_바로_연다(tmp_path):
    _ready(tmp_path)
    assert _check(tmp_path) == ["open"]


def test_가상환경이_없으면_설치하고_빌드한다(tmp_path):
    _put(tmp_path, "host/requirements.txt")
    _put(tmp_path, "app/pubspec.yaml")
    assert _check(tmp_path) == ["setup", "build"]


def test_의존성이_바뀌면_다시_설치한다(tmp_path):
    _ready(tmp_path)
    _put(tmp_path, "host/requirements.txt", age=0)
    assert _check(tmp_path) == ["setup", "open"]


def test_설치_표시가_없으면_한_번_설치한다(tmp_path):
    _ready(tmp_path)
    (tmp_path / MARK).unlink()
    assert _check(tmp_path) == ["setup", "open"]


@pytest.mark.parametrize("changed", ["app/lib/ui/a.dart", "app/pubspec.yaml", "app/assets/logo.png", "app/windows/runner/main.cpp"])
def test_앱_원본이_바뀌면_다시_빌드한다(tmp_path, changed):
    _ready(tmp_path)
    _put(tmp_path, changed, age=0)
    assert _check(tmp_path) == ["build"]


def test_빌드_결과_폴더의_변화는_빌드_이유가_아니다(tmp_path):
    _ready(tmp_path)
    _put(tmp_path, "app/build/windows/x64/other.txt", age=0)
    assert _check(tmp_path) == ["open"]


def test_Flutter_가_없어도_실행_파일이_있으면_연다(tmp_path):
    _ready(tmp_path)
    _put(tmp_path, "app/lib/ui/a.dart", age=0)
    assert _check(tmp_path, flutter="no") == ["open"]


def test_Flutter_도_실행_파일도_없으면_멈춘다(tmp_path):
    _put(tmp_path, "host/requirements.txt", age=100)
    _put(tmp_path, PYTHON, age=50)
    _put(tmp_path, MARK, age=10)
    assert _check(tmp_path, flutter="no") == ["stop"]


def test_한글과_빈칸이_든_폴더도_읽는다(tmp_path):
    root = tmp_path / "10월 팀 프로젝트"
    _ready(root)
    assert _check(root) == ["open"]


def test_시작_파일은_판단_스크립트를_부른다():
    text = (ROOT / "start_app.bat").read_text(encoding="utf-8")
    assert "launcher_check.ps1" in text and "setup_host.bat" in text and "run_app.bat" in text


def test_설치_파일은_멈추지_않는_인자를_받는다():
    text = (ROOT / "setup_host.bat").read_text(encoding="utf-8")
    assert "/quiet" in text and ".requirements-installed" in text


def test_README_는_파일_하나를_먼저_안내한다():
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "`start_app.bat` 하나만" in text and "setup_host.bat" not in text


def test_다트만_바뀐_빌드는_실행_파일_시각이_그대로여도_다시_빌드하지_않는다(tmp_path):
    # 11/06 실제 실행: 빌드는 data/app.so 만 새로 쓰고 실행 파일은 건드리지 않아 켤 때마다 다시 빌드했다
    _ready(tmp_path)
    _put(tmp_path, "app/lib/ui/a.dart", age=100)
    _put(tmp_path, "app/build/windows/x64/runner/Release/data/app.so", age=50)
    assert _check(tmp_path) == ["open"]


def test_빌드가_만드는_폴더는_빌드_이유가_아니다(tmp_path):
    _ready(tmp_path)
    _put(tmp_path, "app/windows/flutter/ephemeral/generated_config.cmake", age=0)
    assert _check(tmp_path) == ["open"]


def test_앱_창_설정이_바뀌면_빌드한다(tmp_path):
    _ready(tmp_path)
    _put(tmp_path, "app/windows/CMakeLists.txt", age=0)
    assert _check(tmp_path) == ["build"]


def _free_drive() -> str | None:
    for letter in "ZYXVUTSR":
        if not Path(f"{letter}:\\").exists():
            return f"{letter}:"
    return None


@pytest.fixture
def build_world(tmp_path):
    """run_app.bat 을 옮긴 폴더와 가짜 flutter. 빌드를 부르면 기록을 남기고 실패해 exe 를 열지 않는다."""
    mine = tmp_path / "mine"
    other = tmp_path / "other"
    for root in (mine, other):
        _put(root, "app/pubspec.yaml")
    (mine / "run_app.bat").write_bytes((ROOT / "run_app.bat").read_bytes())
    tools = tmp_path / "tools"
    tools.mkdir()
    log = tmp_path / "flutter.log"
    (tools / "flutter.bat").write_text('@echo off\r\necho %CD%>>"%FLUTTER_LOG%"\r\nexit /b 1\r\n', encoding="ascii")
    drive = _free_drive()
    if drive is None:
        pytest.skip("빈 드라이브 문자가 없다")
    yield mine, other, tools, log, drive
    subprocess.run(["subst", drive, "/d"], capture_output=True)


def _run_app(mine, tools, drive):
    env = {**os.environ, "DEMO_DRIVE": drive, "PATH": f"{tools};{os.environ['PATH']}", "FLUTTER_LOG": str(tools.parent / "flutter.log")}
    return subprocess.run(["cmd", "/c", str(mine / "run_app.bat")], env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="cp949", errors="replace", timeout=60)


def test_드라이브가_다른_폴더를_가리키면_빌드하지_않고_멈춘다(build_world):
    mine, other, tools, log, drive = build_world
    subprocess.run(["subst", drive, str(other)], check=True)
    done = _run_app(mine, tools, drive)
    assert done.returncode == 1 and "another folder" in done.stdout
    assert not log.exists()
    assert [p.name for p in mine.iterdir() if p.name.startswith(".drive-check")] == []


def test_드라이브가_이_폴더를_가리키면_빌드한다(build_world):
    mine, _, tools, log, drive = build_world
    subprocess.run(["subst", drive, str(mine)], check=True)
    _run_app(mine, tools, drive)
    assert log.exists()
    assert [p.name for p in mine.iterdir() if p.name.startswith(".drive-check")] == []
