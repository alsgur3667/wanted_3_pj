"""화면 대조: 이슈의 «## 화면 기준»을 읽고, 촬영 시험으로 그림을 만든다(11/08 실시험 3 — 평면 사무실이 통과했다)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from agent_host.jobs.screens import parse_screen_spec, run_shots, spec_problem

ISSUE = """## 만들 것
사무실을 비스듬히 내려다본 입체로 그린다

## 화면 기준
그림: orig-office.png, orig-office-zoom.png
촬영: app/test_shots/office_shot_test.dart
- 바닥이 마름모 격자다(비스듬히 내려다본 시점)
- 업무석 · 회의실 · 휴게 공간이 벽으로 이어진 한 사무실이다
- 책상 · 의자가 입체 상자로 보인다

## 확인 방법
위젯 시험이 통과한다
"""


def test_화면_기준을_읽는다():
    spec = parse_screen_spec(ISSUE)
    assert spec.refs == ["orig-office.png", "orig-office-zoom.png"]
    assert spec.shot == "app/test_shots/office_shot_test.dart"
    assert spec.points == ["바닥이 마름모 격자다(비스듬히 내려다본 시점)", "업무석 · 회의실 · 휴게 공간이 벽으로 이어진 한 사무실이다",
                           "책상 · 의자가 입체 상자로 보인다"]
    assert spec.package == "app" and spec.shot_name == "office_shot_test.dart"


def test_화면_기준이_없으면_None():
    assert parse_screen_spec("## 만들 것\n저장 API\n\n## 확인 방법\n200 을 준다") is None


def test_뿌리_패키지의_촬영_경로도_읽는다():
    spec = parse_screen_spec("## 화면 기준\n그림: a.png\n촬영: test_shots/a_shot_test.dart\n- 하나\n- 둘\n")
    assert spec.package == "." and spec.shot_name == "a_shot_test.dart"


def test_화면_기준의_문제를_찾는다():
    refs = {"orig-office.png", "orig-office-zoom.png", "office.js"}
    assert spec_problem(parse_screen_spec(ISSUE), refs) is None
    assert "nope.png" in spec_problem(parse_screen_spec(ISSUE.replace("orig-office-zoom.png", "nope.png")), refs)
    assert "그림" in spec_problem(parse_screen_spec(ISSUE.replace("orig-office.png, orig-office-zoom.png", "office.js")), refs)
    assert "촬영" in spec_problem(parse_screen_spec(ISSUE.replace("app/test_shots/office_shot_test.dart", "app/test/office_test.dart")), refs)
    two_short = "## 화면 기준\n그림: orig-office.png\n촬영: app/test_shots/o_shot_test.dart\n- 하나\n"
    assert "2" in spec_problem(parse_screen_spec(two_short), refs)


FAKE_FLUTTER = r'''
import json, os, sys
args = sys.argv[1:]
if args[:2] == ["pub", "get"]:
    os.makedirs(".dart_tool", exist_ok=True)
    sys.exit(0)
assert args[0] == "test" and "--update-goldens" in args, args
shot = args[1]
folder = os.path.dirname(shot)
if os.path.exists(os.path.join(folder, "old.png")):
    print(json.dumps({"type": "testStart", "test": {"id": 1, "name": "남은 그림"}}))
    print(json.dumps({"type": "testDone", "testID": 1, "result": "failure", "hidden": False}))
    sys.exit(1)
with open(os.path.join(folder, "office.png"), "wb") as f:
    f.write(b"\x89PNG\r\n\x1a\nfake")
print(json.dumps({"type": "testStart", "test": {"id": 1, "name": "사무실 촬영"}}))
print(json.dumps({"type": "testDone", "testID": 1, "result": "success", "hidden": False}))
'''


def _repo(tmp_path: Path) -> Path:
    shots = tmp_path / "c" / "app" / "test_shots"
    shots.mkdir(parents=True)
    (shots / "office_shot_test.dart").write_text("void main() {}", encoding="utf-8")
    (shots / "old.png").write_bytes(b"committed")     # 작업자가 커밋한 그림은 믿지 않는다
    fake = tmp_path / "fake_flutter.py"
    fake.write_text(FAKE_FLUTTER, encoding="utf-8")
    return fake


def test_촬영_시험을_돌려_새로_만든_그림만_모은다(tmp_path):
    fake = _repo(tmp_path)
    spec = parse_screen_spec(ISSUE)
    run = run_shots(tmp_path / "c", spec, timeout=60, flutter=[sys.executable, str(fake)])
    assert run.ok, run.output
    assert [p.name for p in run.pngs] == ["office.png"]


def test_촬영_시험이_실패하면_그림이_있어도_실패다(tmp_path):
    fake = _repo(tmp_path)
    fake.write_text(FAKE_FLUTTER.replace('"success"', '"failure"'), encoding="utf-8")
    run = run_shots(tmp_path / "c", parse_screen_spec(ISSUE), timeout=60, flutter=[sys.executable, str(fake)])
    assert not run.ok and "사무실 촬영" in run.output


def test_촬영_시험_파일이_없으면_실패다(tmp_path):
    fake = _repo(tmp_path)
    (tmp_path / "c" / "app" / "test_shots" / "office_shot_test.dart").unlink()
    run = run_shots(tmp_path / "c", parse_screen_spec(ISSUE), timeout=60, flutter=[sys.executable, str(fake)])
    assert not run.ok and not run.pngs and "office_shot_test.dart" in run.output
