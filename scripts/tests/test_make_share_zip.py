"""공유용 배포본 zip 만들기(11/16 설계 «공유용 배포본»)."""

from __future__ import annotations

import os
import subprocess
import zipfile
from pathlib import Path

import pytest

import make_share_zip as share

FOLDER = "AIAgency-1.0.0-20261116"


def touch(path: Path, text: str = "x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "repo"
    for rel in ("host/agent_host/__main__.py", "host/agent_host/api.py", "host/agents/a.yaml", "host/fileflow/f.py", "host/prompts/p.md",
                "host/requirements.txt", "host/.env.example", "host/.env", "host/Dockerfile", "host/tests/test_x.py",
                "host/agent_host/__pycache__/api.cpython-312.pyc", "host/.venv/Scripts/python.exe",
                "packaging/share/start.bat", "packaging/share/launch.ps1", "packaging/share/안내.txt"):
        touch(root / rel)
    touch(root / "app/pubspec.yaml", "name: agent_desktop\nversion: 1.2.3+4\n")
    release = root / "app/build/windows/x64/runner/Release"
    for rel in ("agent_desktop.exe", "flutter_windows.dll", "data/app.so", "data/flutter_assets/AssetManifest.bin"):
        touch(release / rel)
    dlls = [touch(tmp_path / "sys" / n) for n in share.RUNTIME_DLLS]
    return root, release, dlls


def names(entries):
    return sorted(arc for _, arc in entries)


def test_버전은_pubspec_의_빌드_번호_앞이다(repo):
    root, _, _ = repo
    assert share.app_version(root / "app/pubspec.yaml") == "1.2.3"


def test_모으기는_앱_호스트_시작_파일을_넣고_비밀_시험_실행_환경은_뺀다(repo):
    root, release, dlls = repo
    got = names(share.collect(root, release, dlls, FOLDER))
    must = [f"{FOLDER}/시작.bat", f"{FOLDER}/안내.txt", f"{FOLDER}/app/launch.ps1", f"{FOLDER}/app/agent_desktop.exe", f"{FOLDER}/app/data/app.so",
            f"{FOLDER}/app/msvcp140.dll", f"{FOLDER}/host/agent_host/__main__.py", f"{FOLDER}/host/agents/a.yaml", f"{FOLDER}/host/fileflow/f.py",
            f"{FOLDER}/host/prompts/p.md", f"{FOLDER}/host/requirements.txt", f"{FOLDER}/host/.env.example"]
    for name in must:
        assert name in got, name
    for bad in (".env", "Dockerfile", "tests", ".venv", "__pycache__"):
        assert not [n for n in got if bad in n.split("/") or n.endswith("/" + bad)], bad
    assert not [n for n in got if n.endswith(".pyc")]


def test_목록_검사는_빠진_것과_들어가면_안_되는_것을_알린다():
    good = [f"{FOLDER}/시작.bat", f"{FOLDER}/app/launch.ps1", f"{FOLDER}/app/agent_desktop.exe", f"{FOLDER}/host/agent_host/__main__.py"]
    assert share.check(good, FOLDER) == []
    bad = good[1:] + [f"{FOLDER}/host/.env", f"{FOLDER}/host/.venv/Scripts/python.exe", f"{FOLDER}/host/tests/t.py", f"{FOLDER}/host/a.pyc"]
    problems = share.check(bad, FOLDER)
    assert any("시작.bat" in p for p in problems)
    assert sum("들어가면 안 된다" in p for p in problems) == 4


def test_zip_을_쓰고_목록이_어긋나면_지우고_멈춘다(repo, tmp_path):
    root, release, dlls = repo
    out = tmp_path / "dist" / f"{FOLDER}.zip"
    share.write_zip(share.collect(root, release, dlls, FOLDER), out, FOLDER)
    with zipfile.ZipFile(out) as z:
        assert f"{FOLDER}/시작.bat" in z.namelist()
    broken = [e for e in share.collect(root, release, dlls, FOLDER) if not e[1].endswith("시작.bat")]
    with pytest.raises(SystemExit):
        share.write_zip(broken, out, FOLDER)
    assert not out.exists()


# ---------- launch.ps1: Python 고르기(-DryRun) ----------

LAUNCH = Path(__file__).resolve().parents[2] / "packaging" / "share" / "launch.ps1"
SYSTEM = os.environ.get("SystemRoot", r"C:\Windows")


def fake_bin(tmp_path, **tools) -> Path:
    """tools: 이름 → 그 명령이 낼 Python 버전(예: {"py": {"3.11"}, "python": "3.10"}). uv 는 True 면 있다."""
    folder = tmp_path / "bin"
    folder.mkdir()
    if tools.get("uv"):
        (folder / "uv.cmd").write_text("@echo off\r\necho uv 0.9\r\n", encoding="ascii")
    if "py" in tools:
        lines = ["@echo off"] + [f'if "%1"=="-{v}" (echo {v}& exit /b 0)' for v in sorted(tools["py"])] + ["exit /b 1"]
        (folder / "py.cmd").write_text("\r\n".join(lines) + "\r\n", encoding="ascii")
    if "python" in tools:
        (folder / "python.cmd").write_text(f"@echo off\r\necho {tools['python']}\r\n", encoding="ascii")
    return folder


def launch(root: Path, bin_dir: Path) -> subprocess.CompletedProcess:
    env = {**os.environ, "PATH": f"{bin_dir};{SYSTEM}\\System32;{SYSTEM}\\System32\\WindowsPowerShell\\v1.0"}
    return subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(LAUNCH), "-Root", str(root), "-DryRun"],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", env=env, timeout=60)


@pytest.fixture
def share_root(tmp_path):
    root = tmp_path / "AIAgency 한글 폴더"
    touch(root / "host" / "requirements.txt")
    return root


@pytest.mark.skipif(os.name != "nt", reason="Windows 전용")
def test_uv_가_있으면_uv_를_쓴다(tmp_path, share_root):
    got = launch(share_root, fake_bin(tmp_path, uv=True, python="3.10"))
    assert got.returncode == 0 and "python: uv" in got.stdout


@pytest.mark.skipif(os.name != "nt", reason="Windows 전용")
def test_uv_가_없으면_py_로_312_다음_311_을_찾는다(tmp_path, share_root):
    got = launch(share_root, fake_bin(tmp_path, py={"3.11"}))
    assert got.returncode == 0 and "python: py -3.11" in got.stdout


@pytest.mark.skipif(os.name != "nt", reason="Windows 전용")
def test_맞는_Python_이_없으면_설치_안내를_보이고_멈춘다(tmp_path, share_root):
    got = launch(share_root, fake_bin(tmp_path, python="3.10"))
    assert got.returncode == 2 and "Python 3.11 또는 3.12" in got.stdout


@pytest.mark.skipif(os.name != "nt", reason="Windows 전용")
def test_이미_설치했으면_설치를_건너뛴다(tmp_path, share_root):
    touch(share_root / "host" / ".venv" / "Scripts" / "python.exe")
    touch(share_root / "host" / ".venv" / ".requirements-installed")
    got = launch(share_root, fake_bin(tmp_path))
    assert got.returncode == 0 and "installed" in got.stdout
