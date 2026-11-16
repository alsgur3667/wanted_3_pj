"""공유용 배포본 zip 을 만든다(11/16 설계 «공유용 배포본»).

    python scripts/make_share_zip.py               # 커밋한 코드로 빌드하고 dist/ 에 zip
    python scripts/make_share_zip.py --skip-build  # 이미 빌드한 앱으로 묶기만
    python scripts/make_share_zip.py --allow-dirty # 커밋하지 않은 변경이 있어도(시험용)

받는 사람에게 갈 코드가 커밋과 같도록 기본은 깨끗한 작업 폴더에서만 만든다. 앱은 가상 드라이브(subst)로 빌드해
저장소 경로의 한글 문제를 피한다(run_app.bat 과 같은 방법). 만든 zip 의 목록을 검사해, 들어가면 안 되는 것(.env · .venv ·
tests · .pyc)이 있거나 꼭 있어야 할 것이 빠졌으면 zip 을 지우고 멈춘다.
"""

from __future__ import annotations

import argparse
import os
import re
import shutil
import string
import subprocess
import sys
import zipfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RUNTIME_DLLS = ("msvcp140.dll", "vcruntime140.dll", "vcruntime140_1.dll")     # 받는 PC 에 Visual C++ 런타임이 없어도 열리게
HOST_DIRS = ("agent_host", "agents", "fileflow", "prompts")
HOST_FILES = ("requirements.txt", ".env.example")
SKIP_PARTS = {".venv", "tests", "__pycache__", ".pytest_cache", "node_modules"}
SKIP_SUFFIXES = (".pyc", ".pyo", ".db", ".log", ".sqlite")
RELEASE = Path("app/build/windows/x64/runner/Release")


def app_version(pubspec: Path) -> str:
    """pubspec.yaml 의 version(1.2.3+4) 에서 빌드 번호 앞(1.2.3)."""
    m = re.search(r"^version:\s*([^\s+]+)", Path(pubspec).read_text(encoding="utf-8"), re.M)
    if not m:
        raise SystemExit("pubspec.yaml 에서 version 을 찾지 못했다")
    return m.group(1)


def _secret(name: str) -> bool:
    """.env · .env.local · .env.dev 같은 것. 빈 보기 파일(.env.example)만 넣는다"""
    return name.startswith(".env") and name != ".env.example"


def _skip(rel: Path) -> bool:
    return bool(SKIP_PARTS & set(rel.parts)) or rel.suffix in SKIP_SUFFIXES or _secret(rel.name)


def tracked_host_files(root: Path) -> list[Path]:
    """호스트 폴더에서 git 이 추적하는 파일만. 무시된 파일(*.db · .env.local 등)이 배포본에 딸려 가지 않고, zip 이 커밋과 같다(최종 검토 3)."""
    names = [f"host/{d}" for d in HOST_DIRS] + [f"host/{f}" for f in HOST_FILES]
    out = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--", *names], capture_output=True, check=True).stdout
    return [Path(root) / n.decode("utf-8") for n in out.split(b"\0") if n]


def collect(root: Path, release: Path, dlls: list[Path], folder: str, host_files: list[Path]) -> list[tuple[Path, str]]:
    """(원본 파일, zip 안 이름) 목록. 이름은 «폴더/…» 이고 구분자는 / 다. host_files 는 넣을 후보(보통 git 이 추적하는 파일)."""
    root, release = Path(root), Path(release)
    entries: list[tuple[Path, str]] = []
    share = root / "packaging" / "share"
    entries += [(share / "start.bat", f"{folder}/시작.bat"), (share / "안내.txt", f"{folder}/안내.txt"), (share / "launch.ps1", f"{folder}/app/launch.ps1")]
    for path in sorted(p for p in release.rglob("*") if p.is_file()):
        entries.append((path, f"{folder}/app/{path.relative_to(release).as_posix()}"))
    entries += [(Path(dll), f"{folder}/app/{Path(dll).name}") for dll in dlls]
    host = root / "host"
    for path in sorted(Path(p) for p in host_files):
        rel = path.relative_to(host)
        if path.is_file() and not _skip(rel) and (rel.parts[0] in HOST_DIRS or rel.as_posix() in HOST_FILES):
            entries.append((path, f"{folder}/host/{rel.as_posix()}"))
    return entries


def check(names: list[str], folder: str) -> list[str]:
    """zip 안 이름 목록 검사. 문제를 글로 돌려준다(없으면 빈 목록)."""
    problems = []
    for need in (f"{folder}/시작.bat", f"{folder}/app/launch.ps1", f"{folder}/app/agent_desktop.exe", f"{folder}/host/agent_host/__main__.py"):
        if need not in names:
            problems.append(f"빠졌다: {need}")
    for name in names:
        parts = name.split("/")
        if set(parts) & SKIP_PARTS or name.endswith(SKIP_SUFFIXES) or any(_secret(p) for p in parts):
            problems.append(f"들어가면 안 된다: {name}")
    return problems


def write_zip(entries: list[tuple[Path, str]], out: Path, folder: str) -> None:
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
            for src, arc in entries:
                if arc.endswith(".bat"):     # 저장소는 LF 로 저장한다. cmd 는 CRLF 가 안전하다
                    z.writestr(arc, Path(src).read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
                else:
                    z.write(src, arc)
    except BaseException:     # 쓰다 실패하면 반쯤 만든 zip 을 남기지 않는다
        out.unlink(missing_ok=True)
        raise
    with zipfile.ZipFile(out) as z:
        problems = check(z.namelist(), folder)
    if problems:
        out.unlink()
        raise SystemExit("zip 목록이 어긋나 지웠다:\n  " + "\n  ".join(problems))


def _git(*args: str) -> str:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, encoding="utf-8", check=True).stdout


def _free_drive() -> str:
    used = {p[0].upper() for p in (f"{d}:\\" for d in string.ascii_uppercase) if os.path.exists(p)}
    for letter in "QRSTUVWXYZ":
        if letter not in used:
            return f"{letter}:"
    raise SystemExit("빈 드라이브 문자가 없다(Q~Z)")


def build(version: str) -> None:
    """가상 드라이브로 앱을 릴리스 빌드한다. 저장소 경로의 한글 때문에 Flutter 빌드가 실패한다(#179)."""
    shutil.rmtree(ROOT / RELEASE, ignore_errors=True)     # flutter build 는 Release 를 비우지 않는다. 옛 파일이 zip 에 딸려 가지 않게
    drive = _free_drive()
    subprocess.run(["subst", drive, str(ROOT)], check=True)
    try:
        flutter = shutil.which("flutter") or "flutter"
        subprocess.run([flutter, "build", "windows", "--release", "--no-tree-shake-icons", f"--dart-define=APP_VERSION={version}"],
                       cwd=f"{drive}\\app", check=True, shell=flutter.lower().endswith((".bat", ".cmd")))
    finally:
        subprocess.run(["subst", drive, "/D"], check=False)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--skip-build", action="store_true")
    parser.add_argument("--allow-dirty", action="store_true")
    a = parser.parse_args()
    if not a.allow_dirty and _git("status", "--porcelain").strip():
        raise SystemExit("커밋하지 않은 변경이 있다. 받는 사람에게 갈 코드가 커밋과 같도록 먼저 커밋한다(시험이면 --allow-dirty)")
    version = app_version(ROOT / "app" / "pubspec.yaml")
    if not a.skip_build:
        build(version)
    release = ROOT / RELEASE
    if not (release / "agent_desktop.exe").exists():
        raise SystemExit(f"빌드한 앱이 없다: {release}")
    system = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
    dlls = [system / name for name in RUNTIME_DLLS]
    missing = [d for d in dlls if not d.exists()]
    if missing:
        raise SystemExit(f"Visual C++ 런타임 DLL 이 없다: {missing}")
    folder = f"AIAgency-{version}-{datetime.now():%Y%m%d}"
    out = ROOT / "dist" / f"{folder}.zip"
    write_zip(collect(ROOT, release, dlls, folder, tracked_host_files(ROOT)), out, folder)
    commit = _git("rev-parse", "--short", "HEAD").strip()
    print(f"만들었다: {out} ({out.stat().st_size / 1e6:.1f} MB, 커밋 {commit})")


if __name__ == "__main__":
    sys.exit(main())
