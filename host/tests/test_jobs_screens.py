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


def test_촬영_경로_뒤의_설명은_빼고_읽는다():
    """11/09 실시험 3 덩어리 11: 총괄이 «촬영: app/test_shots/office_small_props_shot_test.dart (앱이 쓰는 … 로 방 전체를 찍는다)» 로 써서
    계획 검사가 경로 꼴이 아니라며 계획 전체를 거부했고 방향이 실패로 멈췄다."""
    issue = ("## 화면 기준\n그림: orig-office.png\n"
             "촬영: `app/test_shots/office_small_props_shot_test.dart` (앱이 쓰는 `OfficeRoomPainter` 로 방 전체를 찍는다)\n- 하나\n- 둘\n")
    spec = parse_screen_spec(issue)
    assert spec.shot == "app/test_shots/office_small_props_shot_test.dart"
    assert spec_problem(spec, {"orig-office.png"}) is None
    assert parse_screen_spec("## 화면 기준\n그림: a.png\n촬영: app/test_shots/a_shot_test.dart — 방 전체\n- 하나\n- 둘\n").shot == "app/test_shots/a_shot_test.dart"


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


FAKE_ALL = r'''
import json, os, sys
args = sys.argv[1:]
if args[:2] == ["pub", "get"]:
    os.makedirs(".dart_tool", exist_ok=True)
    sys.exit(0)
assert args[0] == "test" and args[1] == "test_shots" and "--update-goldens" in args, args
if os.path.exists(os.path.join("test_shots", "old.png")):
    sys.exit(3)
for i, name in enumerate(("office.png", "room.png"), 1):
    with open(os.path.join("test_shots", name), "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\nfake")
    print(json.dumps({"type": "testStart", "test": {"id": i, "name": name}}))
    print(json.dumps({"type": "testDone", "testID": i, "result": "RESULT" if i == 2 else "success", "hidden": False}))
'''


def _all_repo(tmp_path: Path, result: str = "success") -> Path:
    shots = tmp_path / "c" / "app" / "test_shots"
    shots.mkdir(parents=True)
    for name in ("office_shot_test.dart", "room_shot_test.dart"):
        (shots / name).write_text("void main() {}", encoding="utf-8")
    (shots / "old.png").write_bytes(b"committed")     # 커밋된 그림은 이슈 몇 개 전 모습일 수 있다(11/09 #73 리뷰)
    fake = tmp_path / "fake_all.py"
    fake.write_text(FAKE_ALL.replace("RESULT", result), encoding="utf-8")
    return fake


def test_합친_결과의_촬영_시험을_한_번에_모두_돌려_새_그림을_모은다(tmp_path):
    """11/09 실시험 3: 덩어리 끝 리뷰가 커밋된 낡은 그림을 보았다. 덩어리 끝에는 실행기가 모든 촬영을 새로 찍는다."""
    from agent_host.jobs.screens import run_all_shots
    fake = _all_repo(tmp_path)
    run = run_all_shots(tmp_path / "c", timeout=60, flutter=[sys.executable, str(fake)])
    assert run.ok, run.output
    assert [p.name for p in run.pngs] == ["office.png", "room.png"]


def test_일부_촬영이_실패해도_찍힌_그림은_남기고_실패를_알린다(tmp_path):
    from agent_host.jobs.screens import run_all_shots
    fake = _all_repo(tmp_path, result="failure")
    run = run_all_shots(tmp_path / "c", timeout=60, flutter=[sys.executable, str(fake)])
    assert not run.ok and [p.name for p in run.pngs] == ["office.png", "room.png"] and "room.png" in run.output


def test_촬영_시험이_없는_저장소는_None(tmp_path):
    from agent_host.jobs.screens import run_all_shots
    (tmp_path / "c" / "app" / "test").mkdir(parents=True)
    assert run_all_shots(tmp_path / "c", timeout=60, flutter=[sys.executable, "-c", "raise SystemExit(9)"]) is None


def test_촬영_시험_파일이_없으면_실패다(tmp_path):
    fake = _repo(tmp_path)
    (tmp_path / "c" / "app" / "test_shots" / "office_shot_test.dart").unlink()
    run = run_shots(tmp_path / "c", parse_screen_spec(ISSUE), timeout=60, flutter=[sys.executable, str(fake)])
    assert not run.ok and not run.pngs and "office_shot_test.dart" in run.output


def _png(path: Path, size=(300, 200), mark=None):
    from PIL import Image
    img = Image.new("RGB", size, (20, 20, 30))
    if mark:
        x0, y0, x1, y1 = mark
        for x in range(x0, x1):
            for y in range(y0, y1):
                img.putpixel((x, y), (255, 0, 0))
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)
    return path


def test_그림을_겹쳐_자른_3x3_조각으로_키운다(tmp_path):
    """11/09 실시험 3: 판정자가 기준 그림 속 고양이(45px)의 자세를 두 번 반대로 읽었다. 작은 물건은 키운 조각으로 보게 한다."""
    from PIL import Image
    from agent_host.jobs.screens import zoom_tiles
    src = _png(tmp_path / "orig.png", mark=(270, 180, 290, 195))     # 오른쪽 아래 끝에 빨간 점
    tiles = zoom_tiles(src, tmp_path / "zoom", "ref-orig")
    assert [t.name for t in tiles] == [f"ref-orig-{r}{c}.png" for r in (1, 2, 3) for c in (1, 2, 3)]
    first = Image.open(tiles[0])
    assert first.width > 300 * 0.4 and first.height > 200 * 0.4     # 자른 조각보다 크게 키웠다
    red = [t.name for t in tiles if (255, 0, 0) in {c for _, c in Image.open(t).convert("RGB").getcolors(1 << 20)}]
    assert red == ["ref-orig-33.png"]


def test_그림이_아니면_조각을_만들지_않는다(tmp_path):
    from agent_host.jobs.screens import zoom_tiles
    bad = tmp_path / "x.png"
    bad.write_bytes(b"\x89PNG fake")
    assert zoom_tiles(bad, tmp_path / "zoom", "shot-x") == []
