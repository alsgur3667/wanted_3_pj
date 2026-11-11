"""Flutter 가 든 저장소의 시험(11/08 계획 Task 9).

프로젝트 시험은 폴더마다 pytest · flutter test 를 돌려 실패 이름을 «폴더::이름» 으로 합친다.
인수 시험은 지금처럼 pytest 로 쓰고, 화면은 도우미 `flutter_accept(dart 코드, 패키지 폴더)` 로 위젯 시험을 돌려 확인한다.
시험 파일 보존 검사 · 판정 · 비공개 보관이 모두 pytest 기준이라 그대로 쓰기 위해서다.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass
from pathlib import Path

from agent_host.jobs.proc import run_cmd

FLUTTER = shutil.which("flutter") or "flutter"
SKIP_DIRS = {".git", ".dart_tool", "build", "node_modules", ".venv", "venv", ".worktrees", ".auto-ref"}
PY_MARKERS = ("pyproject.toml", "pytest.ini", "setup.cfg", "conftest.py")


@dataclass(frozen=True)
class TestCmd:
    __test__ = False     # pytest 가 시험 클래스로 모으지 않게 한다
    kind: str     # "pytest" | "flutter"
    cwd: str      # 저장소 기준 상대 경로


def _dirs(repo: Path, depth: int):
    yield repo, 0
    stack = [(repo, 0)]
    while stack:
        here, d = stack.pop()
        if d >= depth:
            continue
        for child in sorted(p for p in here.iterdir() if p.is_dir() and p.name not in SKIP_DIRS and not p.name.startswith(".")):
            yield child, d + 1
            stack.append((child, d + 1))


def detect_test_cmds(repo: Path) -> list[TestCmd]:
    repo = Path(repo)
    found: list[TestCmd] = []
    for folder, _ in _dirs(repo, 2):
        if (folder / "pubspec.yaml").exists():
            found.append(TestCmd("flutter", folder.relative_to(repo).as_posix() or "."))
    if any((repo / m).exists() for m in PY_MARKERS) or any(repo.glob("*.py")):
        found.append(TestCmd("pytest", "."))
    else:
        for child in sorted(p for p in repo.iterdir() if p.is_dir() and p.name not in SKIP_DIRS and not p.name.startswith(".")):
            if any((child / m).exists() for m in PY_MARKERS):
                found.append(TestCmd("pytest", child.name))
    return sorted(found, key=lambda c: c.cwd)


def has_flutter(cmds) -> bool:
    return any(c.kind == "flutter" for c in cmds or ())


def read_flutter_json(text: str):
    from agent_host.jobs.steps import Junit     # steps 가 이 모듈을 import 한다
    names, results, seen = {}, {}, False
    for line in (text or "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict):
            continue
        if e.get("type") == "testStart":
            names[e["test"]["id"]] = e["test"].get("name", "")
        elif e.get("type") == "testDone":
            seen = True
            if not e.get("hidden"):
                results[e["testID"]] = "skipped" if e.get("skipped") else e.get("result")
    if not seen:
        return Junit(0, (), 0, False)
    failed = tuple(names.get(i, str(i)) for i, r in results.items() if r not in ("success", "skipped"))
    return Junit(len(results), failed, sum(1 for r in results.values() if r == "skipped"))


def run_flutter(folder: Path, cmd: TestCmd, timeout: float, env=None) -> tuple[frozenset[str], str, bool]:
    where = Path(folder) / cmd.cwd
    if not (where / ".dart_tool").exists():     # 새 작업 폴더다. 의존성을 먼저 받는다
        got = run_cmd([FLUTTER, "pub", "get"], cwd=where, timeout=timeout, env=env)
        if got.rc != 0:
            return frozenset({f"{cmd.cwd}::(flutter pub get 실패)"}), (got.out + got.err)[-1500:], got.timed_out
    r = run_cmd([FLUTTER, "test", "--reporter", "json"], cwd=where, timeout=timeout, env=env)
    junit = read_flutter_json(r.out)
    if r.timed_out:
        return frozenset(), r.out[-1500:], True
    if not junit.readable:
        return frozenset({f"{cmd.cwd}::(flutter 시험 실행 실패)"}), (r.out + r.err)[-1500:], False
    return frozenset(f"{cmd.cwd}::{n}" for n in junit.failed), r.out[-1500:], False


ACCEPTANCE_RULES = (
    "\n이 저장소에는 Flutter 앱이 있다. 화면 · 위젯 동작은 pytest 시험 안에서 `from flutter_accept import flutter_accept` 로 확인한다. "
    "`r = flutter_accept(dart_code, os.path.join(_ROOT, '앱 폴더'))` 는 dart_code(flutter_test 위젯 시험의 main 이 든 Dart 파일 전체)를 "
    "그 패키지의 test 폴더에 잠깐 넣고 돌린 뒤 지운다. `_ROOT` 는 시험을 돌릴 때 저장소 뿌리 경로로 미리 정의되어 있다. "
    "`assert r.passed, r.failed` 로 판정한다. 위젯 시험은 느리므로 pytest 시험 하나에 flutter_accept 한 번만 부르고, 꼭 필요한 것만 쓴다. "
    "실패하면 r.failed 에 Dart 의 실패 메시지가 함께 나오므로, expect 마다 무엇을 확인하는지 reason 을 단다.\n")

HELPER_SOURCE = r'''
import json, os, secrets, shutil, subprocess, sys


class FailedTests(list):
    """실패한 위젯 시험 이름 목록. 출력하면 Dart 쪽 실패 메시지(expect 의 기대 · 실제 · reason, 시험 줄, print)도 함께 보인다.
    11/09 실시험 3 #117: 이름만 남아 판정자도 작업자도 어느 확인이 떨어졌는지 몰랐다."""

    def __init__(self, names, details):
        super().__init__(names)
        self.details = details

    def __repr__(self):
        if not self:
            return "[]"
        return "\n" + "\n\n".join(f"[{n}]\n{self.details.get(n, '')}".rstrip() for n in self)[:5000]

    __str__ = __repr__


class FlutterResult:
    def __init__(self, total, failed, output):
        self.total, self.failed, self.output = total, failed, output
        self.passed = total > 0 and not failed

    def __repr__(self):
        return f"FlutterResult(total={self.total}, failed={self.failed!r})"


NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)     # 대기열 실행기 안에서 명령마다 콘솔 창이 뜨지 않게 한다(11/11)


def flutter_accept(dart_code, package_dir, flutter=None, timeout=900):
    flutter = flutter or [shutil.which("flutter") or "flutter"]
    test_dir = os.path.join(package_dir, "test")
    os.makedirs(test_dir, exist_ok=True)
    path = os.path.join(test_dir, f"_acc_{secrets.token_hex(6)}_test.dart")
    with open(path, "w", encoding="utf-8") as f:
        f.write(dart_code)
    try:
        if not os.path.isdir(os.path.join(package_dir, ".dart_tool")):
            subprocess.run([*flutter, "pub", "get"], cwd=package_dir, capture_output=True, timeout=timeout, creationflags=NO_WINDOW)
        done = subprocess.run([*flutter, "test", path, "--reporter", "json"], cwd=package_dir, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=timeout, creationflags=NO_WINDOW)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    names, results, errors, prints = {}, {}, {}, {}
    for line in done.stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get("type") == "testStart":
            names[e["test"]["id"]] = e["test"].get("name", "")
        elif e.get("type") == "testDone" and not e.get("hidden"):
            results[e["testID"]] = e.get("result")
        elif e.get("type") == "error":
            stack = [s for s in str(e.get("stackTrace") or "").splitlines() if "_acc_" in s][:3]
            errors.setdefault(e.get("testID"), []).append("\n".join([str(e.get("error") or "")[:1500], *stack]))
        elif e.get("type") == "print":
            prints.setdefault(e.get("testID"), []).append(str(e.get("message") or ""))
    ids = [i for i, r in results.items() if r != "success"]
    details = {names.get(i, str(i)): "\n".join([*errors.get(i, []), *(["print: " + p for p in prints.get(i, [])[-5:]])]) for i in ids}
    failed = FailedTests([names.get(i, str(i)) for i in ids], details)
    return FlutterResult(len(results), failed, done.stdout[-3000:] + done.stderr[-2000:])
'''
