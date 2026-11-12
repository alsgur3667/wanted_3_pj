"""Flutter 저장소의 프로젝트 시험과 인수 시험(11/08 계획 Task 9)."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from agent_host.jobs import flutter_tests as ft
from agent_host.jobs.proc import CmdResult
from agent_host.jobs.steps import JobSteps, Models

HOST = Path(__file__).resolve().parent.parent
APP = HOST.parent / "app"


def events(*rows):
    return "\n".join(json.dumps(r) for r in rows) + "\n"


def done(i, name, result="success", hidden=False, skipped=False):
    return [{"type": "testStart", "test": {"id": i, "name": name}},
            {"type": "testDone", "testID": i, "result": result, "hidden": hidden, "skipped": skipped}]


def test_read_flutter_json_counts():
    text = events(*done(1, "a"), *done(2, "b"), *done(3, "c", "failure"), *done(4, "loading", hidden=True))
    j = ft.read_flutter_json("garbage line\n" + text)
    assert j.total == 3 and j.failed == ("c",) and j.readable


def test_read_flutter_json_unreadable():
    assert not ft.read_flutter_json("no json here").readable


def test_detect_test_cmds_mixed_repo(tmp_path):
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "pubspec.yaml").write_text("name: app\n", encoding="utf-8")
    (tmp_path / "host").mkdir()
    (tmp_path / "host" / "pyproject.toml").write_text("[project]\nname='h'\n", encoding="utf-8")
    (tmp_path / ".dart_tool").mkdir()
    assert ft.detect_test_cmds(tmp_path) == [ft.TestCmd("flutter", "app"), ft.TestCmd("pytest", "host")]


def test_detect_root_pytest(tmp_path):
    (tmp_path / "shop.py").write_text("x = 1\n", encoding="utf-8")
    assert ft.detect_test_cmds(tmp_path) == [ft.TestCmd("pytest", ".")]


def make_steps(tmp_path, **kw):
    return JobSteps(tmp_path / "repo", tmp_path / "job", "7", object(), Models("h", "h", "h", "h"), work_dir=tmp_path / "work", **kw)


def test_project_tests_merges_names(tmp_path, monkeypatch):
    steps = make_steps(tmp_path, test_cmds=[ft.TestCmd("flutter", "app"), ft.TestCmd("pytest", "host")])
    (tmp_path / "f" / "app" / ".dart_tool").mkdir(parents=True)
    (tmp_path / "f" / "host").mkdir(parents=True)
    calls = []

    def fake(cmd, cwd, timeout, env=None):
        calls.append((Path(cwd).name, cmd[1] if cmd[0] == "flutter" else "pytest"))
        if cmd[0].endswith("flutter") or cmd[0] == "flutter":
            return CmdResult(1, events(*done(1, "shows O key", "failure"), *done(2, "ok")), "", False)
        for a in cmd:
            if a.startswith("--junitxml="):
                Path(a.split("=", 1)[1]).write_text('<testsuite tests="1"><testcase classname="t" name="test_x"><failure/></testcase></testsuite>', encoding="utf-8")
        return CmdResult(1, "", "", False)
    monkeypatch.setattr(ft, "run_cmd", fake)
    monkeypatch.setattr("agent_host.jobs.steps.run_cmd", fake)
    monkeypatch.setattr(ft, "FLUTTER", "flutter")
    failed, _, timed_out = steps._project_tests(tmp_path / "f")
    assert failed == frozenset({"app::shows O key", "host::test_x"}) and not timed_out


def test_flutter_accept_helper_removes_file(tmp_path):
    pkg = tmp_path / "app"
    (pkg / "test").mkdir(parents=True)
    fake = tmp_path / "fake_flutter.py"
    fake.write_text(textwrap.dedent("""
        import json, sys, pathlib
        target = pathlib.Path(sys.argv[2])
        assert target.exists(), target
        body = target.read_text(encoding="utf-8")
        result = "success" if "expect(true" in body else "failure"
        print(json.dumps({"type": "testStart", "test": {"id": 1, "name": "w"}}))
        print(json.dumps({"type": "testDone", "testID": 1, "result": result, "hidden": False, "skipped": False}))
        sys.exit(0 if result == "success" else 1)
    """), encoding="utf-8")
    ns: dict = {}
    exec(ft.HELPER_SOURCE, ns)
    ok = ns["flutter_accept"]("void main() { test('w', () { expect(true, isTrue); }); }", str(pkg), flutter=[sys.executable, str(fake)])
    bad = ns["flutter_accept"]("void main() { test('w', () { expect(1, 2); }); }", str(pkg), flutter=[sys.executable, str(fake)])
    assert ok.passed and not bad.passed and "w" in bad.failed
    assert list((pkg / "test").iterdir()) == []


def test_flutter_accept_shows_dart_failure_message(tmp_path):
    """11/09 실시험 3 #117: 위젯 시험의 실패 메시지(expect 의 기대 · 실제 · reason)를 버리고 시험 이름만 남겨,
    판정자는 «어느 확인이 떨어졌는지 나와 있지 않다»고 추측했고 작업자는 네 번 모두 같은 시험에서 떨어졌다."""
    pkg = tmp_path / "app"
    (pkg / "test").mkdir(parents=True)
    fake = tmp_path / "fake_flutter.py"
    fake.write_text(textwrap.dedent("""
        import json, sys
        print(json.dumps({"type": "testStart", "test": {"id": 1, "name": "w"}}))
        print(json.dumps({"type": "print", "testID": 1, "message": "tag #1 at 430,268"}))
        print(json.dumps({"type": "error", "testID": 1, "isFailure": True,
                          "error": "Expected: <2>\\n  Actual: <1>\\n작업자 #1 이름표를 눌렀는데 다른 카드",
                          "stackTrace": "package:matcher/expect.dart 1:1  fail\\ntest/_acc_ab12_test.dart 42:7  main.<fn>\\n"}))
        print(json.dumps({"type": "testDone", "testID": 1, "result": "failure", "hidden": False, "skipped": False}))
        sys.exit(1)
    """), encoding="utf-8")
    ns: dict = {}
    exec(ft.HELPER_SOURCE, ns)
    r = ns["flutter_accept"]("void main() {}", str(pkg), flutter=[sys.executable, str(fake)])
    assert r.failed == ["w"] and "w" in r.failed     # 이름 목록은 그대로다
    with pytest.raises(AssertionError) as caught:
        assert r.passed, r.failed     # 시험 작성 규칙의 모양 그대로
    shown = str(caught.value)
    assert "다른 카드" in shown and "Actual: <1>" in shown and "_acc_ab12_test.dart 42:7" in shown and "tag #1 at 430,268" in shown
    assert "다른 카드" in repr(r)


def test_design_allows_flutter_only_repo(tmp_path):
    repo = tmp_path / "repo"
    (repo / "app").mkdir(parents=True)
    (repo / "app" / "pubspec.yaml").write_text("name: app\n", encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    steps = make_steps(tmp_path, test_cmds=[ft.TestCmd("flutter", "app")])
    assert steps._supported_repo()


def test_acceptance_prompt_mentions_flutter_helper(tmp_path):
    steps = make_steps(tmp_path, test_cmds=[ft.TestCmd("flutter", "app")])
    assert "flutter_accept" in steps._acceptance_rules()
    assert "reason" in steps._acceptance_rules()     # 11/09 #117: 실패 메시지가 보이니 확인마다 이유를 달게 한다
    assert "flutter_accept" not in make_steps(tmp_path)._acceptance_rules()


@pytest.mark.skipif(not shutil.which("flutter") or not (APP / "pubspec.yaml").exists(), reason="flutter 와 앱 폴더가 있어야 한다")
def test_real_flutter_acceptance_smoke():
    ns: dict = {}
    exec(ft.HELPER_SOURCE, ns)
    dart = "import 'package:flutter_test/flutter_test.dart';\nvoid main() { test('one plus one', () { expect(1 + 1, 2); }); test('wrong', () { expect(1, 2); }); }\n"
    r = ns["flutter_accept"](dart, str(APP))
    assert r.total == 2 and r.failed == ["wrong"]
    assert not [p for p in (APP / "test").iterdir() if p.name.startswith("_acc_")]


def test_acceptance_leftover_removed_after_timeout(tmp_path, monkeypatch):
    """시간 초과로 도우미의 finally 가 돌지 못해도 비공개 인수 시험 파일이 작업 폴더에 남지 않는다."""
    steps = make_steps(tmp_path, test_cmds=[ft.TestCmd("flutter", "app")])
    folder = tmp_path / "tree"
    (folder / "app" / "test").mkdir(parents=True)

    def killed(cmd, cwd, timeout, env=None):
        (folder / "app" / "test" / "_acc_deadbeef_test.dart").write_text("// 비공개 시험", encoding="utf-8")
        return CmdResult(-1, "", "", True)
    monkeypatch.setattr("agent_host.jobs.steps.run_cmd", killed)
    assert steps._run_acceptance("def test_x():\n    pass\n", folder) is None
    assert list((folder / "app" / "test").iterdir()) == []


def _accept_calls(source, tmp_path, monkeypatch):
    """도우미 원본(저장소에 써 넣는 글)을 실행해 flutter 를 부를 때의 creationflags 를 모은다."""
    import subprocess
    import types
    mod = types.ModuleType("flutter_accept")
    exec(source, mod.__dict__)
    seen = []

    def fake(args, **kw):
        seen.append(kw.get("creationflags", 0))
        return subprocess.CompletedProcess(args, 0, "", "")
    monkeypatch.setattr(subprocess, "run", fake)
    mod.flutter_accept("void main() {}", str(tmp_path), flutter=["flutter"])
    return seen


def test_플러터_인수_시험은_콘솔_창을_띄우지_않는다(tmp_path, monkeypatch):
    """11/11: 대기열 실행기 안에서 창 숨김 없이 부르면 명령마다 콘솔 창이 뜬다."""
    import subprocess
    from agent_host.jobs.flutter_tests import HELPER_SOURCE
    no_window = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    seen = _accept_calls(HELPER_SOURCE, tmp_path, monkeypatch)
    assert len(seen) == 2 and all(f & no_window == no_window for f in seen)
