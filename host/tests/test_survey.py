"""살펴보기 · 덩어리 판정 테스트. 모든 파일 작업은 tmp_path 안에서만 한다."""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

from fileflow.scanner import SKIP_HIDDEN
from fileflow.survey import (
    CODE_GLOBS,
    CODE_MARKERS,
    MAX_ITEMS,
    VENV_MARKER,
    Bundle,
    detect_bundle,
    survey,
)


def snapshot(root: Path) -> dict[str, float]:
    return {str(p.relative_to(root)): p.stat().st_mtime for p in root.rglob("*")}


def test_상수가_고정돼_있다() -> None:
    assert CODE_MARKERS == (
        ".git", "package.json", "pyproject.toml", "requirements.txt",
        ".vscode", "go.mod", "Cargo.toml", "pubspec.yaml",
    )
    assert CODE_GLOBS == ("*.sln", "*.csproj")
    assert VENV_MARKER == "pyvenv.cfg"
    assert MAX_ITEMS == 200


def test_detect_code_project(tmp_path: Path) -> None:
    (tmp_path / "my-app" / ".git").mkdir(parents=True)
    assert detect_bundle(tmp_path / "my-app") == Bundle("code", (".git",))


def test_detect_code_by_glob_and_one_level_down(tmp_path: Path) -> None:
    app = tmp_path / "app"
    (app / "src").mkdir(parents=True)
    (app / "App.sln").write_text("x")
    assert detect_bundle(app) == Bundle("code", ("App.sln",))
    other = tmp_path / "other"
    (other / "sub").mkdir(parents=True)
    (other / "sub" / "go.mod").write_text("x")
    assert detect_bundle(other) == Bundle("code", ("sub/go.mod",))


def test_detect_venv_project(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    (proj / ".venv").mkdir(parents=True)
    (proj / "pyproject.toml").write_text("x")
    (proj / ".venv" / "pyvenv.cfg").write_text("x")
    bundle = detect_bundle(proj)
    assert bundle is not None and bundle.kind == "venv"
    assert "pyproject.toml" in bundle.evidence
    assert ".venv/pyvenv.cfg" in bundle.evidence


def test_venv_without_code_marker_is_not_a_bundle(tmp_path: Path) -> None:
    (tmp_path / "x" / "env").mkdir(parents=True)
    (tmp_path / "x" / "env" / "pyvenv.cfg").write_text("x")
    assert detect_bundle(tmp_path / "x") is None


def test_detect_program_folder(tmp_path: Path) -> None:
    zip_dir = tmp_path / "7-Zip"
    zip_dir.mkdir()
    (zip_dir / "7z.exe").write_text("x")
    assert detect_bundle(zip_dir) is None
    (zip_dir / "7z.dll").write_text("x")
    assert detect_bundle(zip_dir) == Bundle("program", ("7z.exe", "7z.dll"))


def test_plain_folder_is_none(tmp_path: Path) -> None:
    (tmp_path / "사진").mkdir()
    (tmp_path / "사진" / "a.jpg").write_text("x")
    assert detect_bundle(tmp_path / "사진") is None


def test_survey_lists_files_and_folders(tmp_path: Path) -> None:
    (tmp_path / "보고서_최종.pdf").write_text("abc")
    (tmp_path / "자료").mkdir()
    (tmp_path / ".env").write_text("x")
    (tmp_path / ".git").mkdir()
    result = survey(tmp_path)
    assert [i.path.name for i in result.items] == ["보고서_최종.pdf", "자료"]
    assert [i.index for i in result.items] == [1, 2]
    assert result.items[0].is_dir is False and result.items[0].size_bytes == 3
    assert result.items[1].is_dir is True and result.items[1].size_bytes == 0
    assert result.items[1].bundle is None
    assert {s.path.name for s in result.skipped} == {".env", ".git"}
    assert result.left_over == 0


def test_survey_sorts_case_insensitive_and_marks_bundle(tmp_path: Path) -> None:
    (tmp_path / "b.txt").write_text("x")
    (tmp_path / "A.txt").write_text("x")
    (tmp_path / "Zed" / ".git").mkdir(parents=True)
    result = survey(tmp_path)
    assert [i.path.name for i in result.items] == ["A.txt", "b.txt", "Zed"]
    assert result.items[2].bundle == Bundle("code", (".git",))


def test_survey_skips_hidden_directory(tmp_path: Path) -> None:
    if sys.platform != "win32":
        return
    hidden = tmp_path / "숨김폴더"
    hidden.mkdir()
    ctypes.windll.kernel32.SetFileAttributesW(str(hidden), 0x2)
    result = survey(tmp_path)
    assert result.items == ()
    assert [(s.path.name, s.reason) for s in result.skipped] == [("숨김폴더", SKIP_HIDDEN)]


def test_survey_caps_items(tmp_path: Path) -> None:
    for n in range(205):
        (tmp_path / f"f{n:03d}.txt").write_text("x")
    result = survey(tmp_path)
    assert len(result.items) == 200
    assert result.left_over == 5
    assert result.items[-1].index == 200


def test_survey_reads_only(tmp_path: Path) -> None:
    (tmp_path / "a.txt").write_text("x")
    (tmp_path / "proj" / ".git").mkdir(parents=True)
    before = snapshot(tmp_path)
    survey(tmp_path)
    assert snapshot(tmp_path) == before
