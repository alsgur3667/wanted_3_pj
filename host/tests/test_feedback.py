"""앱 «의견 보내기»: 의견 · 진단 정보 · 호스트 기록을 zip 하나로 묶는다(11/16 설계 «공유용 배포본»)."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from agent_host import feedback
from agent_host.api import create_app
from agent_host.llm import FakeLLM

HOST = Path(__file__).resolve().parent.parent
H = {"X-Agent-Host": "1"}
HOME = Path(r"C:\Users\kim")


def no_tools(cmd):
    raise FileNotFoundError(cmd[0])


def test_기록에서_사용자_폴더는_물결로_바꾸고_토큰과_쿼리_문자열은_지운다():
    lines = [
        r'INFO: 127.0.0.1:5 - "GET /automation/repos/state?path=C:\Users\kim\work\비밀 계획 HTTP/1.1" 200 OK',
        r"FileNotFoundError: C:\Users\kim\Documents\가계부.xlsx",
        "token ghp_abcdefghijklmnopqrstuvwxyz0123456789 used",
    ]
    got = feedback.mask_log(lines, HOME)
    assert got[0] == 'INFO: 127.0.0.1:5 - "GET /automation/repos/state HTTP/1.1" 200 OK'
    assert got[1] == r"FileNotFoundError: ~\Documents\가계부.xlsx"
    assert "ghp_" not in got[2]


def test_진단은_도구가_없어도_없음으로_끝난다():
    got = feedback.diagnostics("1.0.0", cli=lambda: {"available": False, "alias": None}, run=no_tools)
    assert got["app_version"] == "1.0.0" and got["python"].startswith("3.")
    assert got["claude_cli"] == {"available": False, "alias": None}
    assert got["git"] == "없음" and got["gh"] == "없음" and got["windows"]


def test_묶음은_의견_진단_기록_세_파일이다(tmp_path):
    log = tmp_path / "host.log"
    log.write_text("".join(f"줄 {i}\n" for i in range(400)), encoding="utf-8")
    files = feedback.bundle_files("버튼이 안 눌려요", "1.0.0", True, log, home=HOME, cli=lambda: {"available": True, "alias": "sonnet"}, run=no_tools)
    assert sorted(files) == ["의견.txt", "진단.json", "호스트기록.txt"]
    assert files["의견.txt"] == "버튼이 안 눌려요"
    assert json.loads(files["진단.json"])["claude_cli"]["alias"] == "sonnet"
    lines = files["호스트기록.txt"].splitlines()
    assert len(lines) == feedback.LOG_LINES and lines[-1] == "줄 399"


def test_기록_빼기를_고르면_기록_파일을_넣지_않는다(tmp_path):
    files = feedback.bundle_files("의견", "1.0.0", False, tmp_path / "host.log", home=HOME, cli=lambda: {}, run=no_tools)
    assert "호스트기록.txt" not in files


def test_기록_파일이_없으면_없다고_적는다(tmp_path):
    files = feedback.bundle_files("의견", "1.0.0", True, None, home=HOME, cli=lambda: {}, run=no_tools)
    assert files["호스트기록.txt"] == "(호스트 기록 파일을 찾지 못했어요)"


def test_zip_으로_저장하고_같은_이름이_있으면_덮지_않는다(tmp_path):
    files = {"의견.txt": "a", "진단.json": "{}"}
    first = feedback.save_zip(files, tmp_path, stamp="20261116-120000")
    second = feedback.save_zip(files, tmp_path, stamp="20261116-120000")
    assert first.name == "AIAgency-의견-20261116-120000.zip" and second != first and second.exists()
    with zipfile.ZipFile(first) as z:
        assert sorted(z.namelist()) == ["의견.txt", "진단.json"] and z.read("의견.txt").decode("utf-8") == "a"


def client(tmp_path, monkeypatch):
    log = tmp_path / "host.log"
    log.write_text('INFO: "GET /status?x=1 HTTP/1.1" 200 OK\n', encoding="utf-8")
    monkeypatch.setenv("AGENT_HOST_LOG", str(log))
    monkeypatch.setattr(feedback, "_run", no_tools)
    return TestClient(create_app(HOST, FakeLLM([]), tmp_path / "t.db"), base_url="http://127.0.0.1")


def test_API_미리_보기는_저장하지_않고_파일_내용을_돌려준다(tmp_path, monkeypatch):
    got = client(tmp_path, monkeypatch).post("/feedback/preview", json={"text": "의견", "app_version": "1.0.0", "include_log": True}, headers=H).json()
    assert got["files"]["호스트기록.txt"] == 'INFO: "GET /status HTTP/1.1" 200 OK'
    assert not list(tmp_path.glob("*.zip"))


def test_API_저장은_고른_폴더에_zip_을_만들고_없는_폴더는_거절한다(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    out = tmp_path / "보낼 것"
    out.mkdir()
    got = c.post("/feedback/bundle", json={"text": "의견", "app_version": "1.0.0", "include_log": True, "dest": str(out)}, headers=H).json()
    assert Path(got["path"]).parent == out and Path(got["path"]).exists()
    bad = c.post("/feedback/bundle", json={"text": "의견", "app_version": "1.0.0", "include_log": True, "dest": str(tmp_path / "없음")}, headers=H)
    assert bad.status_code == 422


def test_서버_호스트에는_의견_경로를_열지_않는다(tmp_path, monkeypatch):
    """토큰이 필요한 서버 호스트에서 진단을 읽거나 서버 폴더에 zip 을 쓰지 못하게 한다(최종 검토 6)"""
    app = create_app(HOST, FakeLLM([]), tmp_path / "t.db", require_token=True)
    assert not [r for r in app.routes if getattr(r, "path", "").startswith("/feedback")]


def test_큰_기록도_끝부분만_읽는다(tmp_path):
    log = tmp_path / "host.log"
    log.write_text("".join(f"줄 {i}\n" for i in range(200_000)), encoding="utf-8")
    files = feedback.bundle_files("의견", "1.0.0", True, log, home=HOME, cli=dict, run=no_tools)
    lines = files["호스트기록.txt"].splitlines()
    assert len(lines) == feedback.LOG_LINES and lines[-1] == "줄 199999"
