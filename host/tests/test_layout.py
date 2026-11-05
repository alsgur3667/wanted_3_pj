"""정리 제안 검사 · 카드 답 · 전후 구조 view 테스트. 모든 파일 작업은 tmp_path 안에서만 한다."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from fileflow import layout
from fileflow.destinations import Destination
from fileflow.layout import (
    KEEP,
    LayoutPlan,
    answer,
    check,
    move_items,
    open_questions,
    propose,
    resolve_target,
    view,
)
from fileflow.planner import STATUS_OK, STATUS_RENAMED
from fileflow.survey import Survey, survey


@pytest.fixture
def setup(tmp_path: Path) -> tuple[LayoutPlan, dict[str, int]]:
    """다운로드 폴더 하나와 보낼 곳 셋(문서 · 사진 · 한글 경로 자료)을 만든다."""
    root = tmp_path / "Downloads"
    root.mkdir()
    (root / "report.pdf").write_text("pdf")
    (root / "photo.jpg").write_text("jpg")
    (root / "data.zip").write_text("zip")
    (root / "회의록_1103.hwp").write_text("hwp")
    app = root / "my-app"
    (app / ".git").mkdir(parents=True)
    korean_app = root / "내앱"
    korean_app.mkdir()
    (korean_app / "package.json").write_text("{}")
    venv_app = root / "py-tool"
    venv_app.mkdir()
    (venv_app / "pyproject.toml").write_text("")
    (venv_app / ".venv").mkdir()
    (venv_app / ".venv" / "pyvenv.cfg").write_text("")
    (root / "plain").mkdir()

    docs = tmp_path / "Documents"
    (docs / "과제").mkdir(parents=True)
    pics = tmp_path / "Pictures"
    pics.mkdir()
    korean = tmp_path / "자료"
    korean.mkdir()
    destinations = (
        Destination("문서", docs, ("과제",)),
        Destination("사진", pics, ()),
        Destination("자료", korean, ()),
    )
    result = survey(root)
    plan = LayoutPlan(
        plan_id="ab12cd34",
        survey=result,
        destinations=destinations,
        moves={},
        questions=[],
        kept={},
        extra_allowed=set(),
    )
    index = {item.path.name: item.index for item in result.items}
    return plan, index


def item_of(plan: LayoutPlan, index: int):
    return next(item for item in plan.survey.items if item.index == index)


def test_target_resolution(setup) -> None:
    plan, _ = setup
    docs = plan.destinations[0].path
    assert resolve_target("문서", plan.destinations) == docs
    assert resolve_target("문서/과제", plan.destinations) == docs / "과제"
    absolute = docs.parent / "dev"
    assert resolve_target(str(absolute), plan.destinations) == absolute
    assert resolve_target("없는곳", plan.destinations) is None


@pytest.mark.skipif(sys.platform != "win32", reason="드라이브 문자는 윈도우에만 있다")
def test_check_rejects_other_drive(setup) -> None:
    plan, index = setup
    other = Path("Z:/elsewhere") if plan.survey.root.drive.upper() != "Z:" else Path("Y:/elsewhere")
    plan.extra_allowed.add(str(other).lower())
    reason = check(plan, item_of(plan, index["report.pdf"]), other)
    assert reason is not None and "드라이브" in reason


def test_check_rules(setup, monkeypatch: pytest.MonkeyPatch) -> None:
    plan, index = setup
    docs, _, korean = (d.path for d in plan.destinations)

    # 후보 밖
    outside = docs.parent / "elsewhere"
    assert "후보" in check(plan, item_of(plan, index["report.pdf"]), outside)

    # 시스템 폴더
    monkeypatch.setattr(layout.safety, "protected_roots", lambda: (docs / "sys",))
    assert "시스템" in check(plan, item_of(plan, index["report.pdf"]), docs / "sys" / "x")
    monkeypatch.undo()

    # 자기 자신 · 안쪽: 추가 위치로 허용해도 거절한다
    app = item_of(plan, index["my-app"])
    plan.extra_allowed.add(str(app.path).lower())
    assert "안쪽" in check(plan, app, app.path / "sub")
    assert "안쪽" in check(plan, app, app.path)

    # 가상환경
    assert "가상환경" in check(plan, item_of(plan, index["py-tool"]), docs)

    # 한글 부모 경로의 코드 프로젝트
    assert "ASCII" in check(plan, app, korean)
    assert "ASCII" in check(plan, app, docs / "과제")
    # 이름이 한글인 코드 프로젝트를 ASCII 부모 아래로는 허용
    assert check(plan, item_of(plan, index["내앱"]), docs) is None
    # 평범한 폴더 · 파일은 한글 부모 아래도 허용
    assert check(plan, item_of(plan, index["plain"]), korean) is None
    assert check(plan, item_of(plan, index["report.pdf"]), docs / "과제") is None

    # 경로 길이
    long_target = docs / ("a" * 260)
    assert "길이" in check(plan, item_of(plan, index["report.pdf"]), long_target)


def test_propose_rejects_bad_items(setup) -> None:
    plan, index = setup
    reasons = propose(
        plan,
        moves=[
            (99, "문서"),
            (index["report.pdf"], "문서"),
            (index["report.pdf"], "사진"),
            (index["photo.jpg"], "사진"),
            (index["data.zip"], "문서"),
            (index["회의록_1103.hwp"], "문서/회의록"),
        ],
        questions=[(index["data.zip"], "압축 파일은 어디로?", ["문서/압축", KEEP])],
    )
    assert len(reasons) == 3
    assert any("99" in r for r in reasons)
    docs, pics, _ = (d.path for d in plan.destinations)
    assert plan.moves == {index["photo.jpg"]: pics, index["회의록_1103.hwp"]: docs / "회의록"}
    assert [q.item for q in plan.questions] == [index["data.zip"]]
    # 첫 거절은 다시 제안할 수 있도록 그대로 두기로 정하지 않는다
    assert index["report.pdf"] not in plan.kept
    assert plan.kept[index["plain"]] == "제안 없음"
    assert plan.retried is True


def test_propose_keeps_question_when_item_also_in_moves(setup) -> None:
    plan, index = setup
    zip_item = index["data.zip"]
    reasons = propose(
        plan,
        moves=[(zip_item, "문서")],
        questions=[(zip_item, "압축 파일은 어디로?", ["문서/압축", KEEP])],
    )
    assert reasons == [f"{zip_item}번은 이동과 질문에 함께 있어 질문으로 남겼다"]
    assert zip_item not in plan.moves
    assert [q.item for q in plan.questions] == [zip_item]
    assert zip_item not in plan.kept
    # 안내 줄은 거절이 아니므로 두 번째 제안에도 재시도 안내가 붙지 않는다
    again = propose(
        plan,
        moves=[(zip_item, "문서")],
        questions=[(zip_item, "압축 파일은 어디로?", ["문서/압축", KEEP])],
    )
    assert layout.RETRY_NOTICE not in again
    assert zip_item not in plan.kept


def test_propose_rejects_venv_move_and_unresolvable(setup) -> None:
    plan, index = setup
    reasons = propose(
        plan,
        moves=[(index["py-tool"], "문서"), (index["report.pdf"], "없는곳")],
        questions=[(index["photo.jpg"], "어디로?", ["없는곳/x", KEEP])],
    )
    assert len(reasons) == 3
    assert plan.moves == {}
    assert plan.questions == []


def test_second_rejection_keeps_item(setup) -> None:
    plan, index = setup
    app = index["my-app"]
    first = propose(plan, moves=[(app, "자료")], questions=[])
    assert len(first) == 1
    assert app not in plan.kept
    second = propose(plan, moves=[(app, "자료")], questions=[])
    assert second[0] == "다시 제안해도 어긴 항목은 그대로 둔다"
    assert len(second) == 2
    assert "ASCII" in plan.kept[app]
    assert app not in plan.moves


def test_answer_updates_and_new_location(setup) -> None:
    plan, index = setup
    app = index["my-app"]
    dev = plan.survey.root.parent / "dev"
    reasons = propose(
        plan,
        moves=[],
        questions=[
            (app, "코드 프로젝트는 어디로?", [str(dev), KEEP]),
            (index["data.zip"], "압축 파일은?", ["문서/압축", KEEP]),
        ],
    )
    assert reasons == []
    assert [q.id for q in plan.questions] == [1, 2]
    assert open_questions(plan) == 2

    answer(plan, 1, 0)
    assert plan.moves[app] == dev
    assert str(dev).lower() in plan.extra_allowed
    answer(plan, 2, 1)
    assert index["data.zip"] in plan.kept
    assert index["data.zip"] not in plan.moves
    assert open_questions(plan) == 0

    # 다시 제안해도 답한 질문은 남는다
    propose(plan, moves=[(index["photo.jpg"], "사진")], questions=[])
    assert [q.id for q in plan.questions] == [1, 2]
    assert plan.moves[app] == dev
    assert index["data.zip"] in plan.kept


def test_answer_rejects_violation(setup) -> None:
    plan, index = setup
    venv_item = index["py-tool"]
    outside = plan.survey.root.parent / "dev"
    propose(plan, moves=[], questions=[(venv_item, "가상환경 프로젝트는?", [str(outside), KEEP])])
    with pytest.raises(ValueError, match="가상환경"):
        answer(plan, 1, 0)
    assert str(outside).lower() not in plan.extra_allowed
    assert venv_item not in plan.moves
    assert open_questions(plan) == 1
    with pytest.raises(ValueError):
        answer(plan, 9, 0)


def test_view_marks(setup) -> None:
    plan, index = setup
    dev = plan.survey.root.parent / "dev"
    propose(
        plan,
        moves=[
            (index["회의록_1103.hwp"], "문서/회의록"),
            (index["report.pdf"], "문서/과제"),
        ],
        questions=[
            (index["data.zip"], "압축 파일은?", ["문서/압축", KEEP]),
            (index["my-app"], "코드는?", [str(dev), KEEP]),
        ],
    )
    answer(plan, 2, 0)
    data = view(plan)

    assert data["plan_id"] == "ab12cd34"
    assert data["root"] == str(plan.survey.root)
    assert data["open"] == 1

    before = {node["name"]: node for node in data["before"]}
    assert before["my-app"]["mark"] == "bundle"
    assert ".git" in before["my-app"]["note"]
    assert before["data.zip"]["mark"] == "ask"
    assert before["report.pdf"]["mark"] is None

    after = {node["name"]: node for node in data["after"]}
    docs_node = after["문서"]
    assert docs_node["mark"] is None
    children = {c["name"]: c for c in docs_node["children"]}
    assert children["회의록"]["mark"] == "new"
    assert children["회의록"]["children"][0]["item"] == index["회의록_1103.hwp"]
    assert children["과제"]["mark"] is None

    dev_node = after[str(dev)]
    assert dev_node["mark"] == "new"
    assert dev_node["children"][0]["mark"] == "bundle"

    root_node = next(n for n in data["after"] if n["mark"] == "remain")
    remain = {c["name"]: c for c in root_node["children"]}
    assert remain["data.zip"]["mark"] == "ask"
    assert remain["plain"]["mark"] == "keep"
    assert remain["plain"]["note"] == "제안 없음"
    assert "회의록_1103.hwp" not in remain

    assert data["questions"][0] == {
        "id": 1, "item": index["data.zip"], "text": "압축 파일은?",
        "options": ["문서/압축", KEEP], "choice": None,
    }
    assert data["summary"] == "3개 이동 · 폴더 2개 새로 만듦 · 덩어리 3개 · 확인할 것 1개"


def test_move_items_collision(setup) -> None:
    plan, index = setup
    pics = plan.destinations[1].path
    (pics / "photo.jpg").write_text("old")
    propose(
        plan,
        moves=[(index["photo.jpg"], "사진"), (index["report.pdf"], "문서")],
        questions=[],
    )
    items = {m.source.name: m for m in move_items(plan)}
    photo = items["photo.jpg"]
    assert photo.destination == pics / "photo (1).jpg"
    assert photo.status == STATUS_RENAMED
    assert photo.category == str(pics)
    assert items["report.pdf"].status == STATUS_OK
    assert items["report.pdf"].destination == plan.destinations[0].path / "report.pdf"


def test_view_and_move_do_not_write(setup) -> None:
    plan, index = setup
    propose(plan, moves=[(index["report.pdf"], "문서/새폴더")], questions=[])
    view(plan)
    move_items(plan)
    assert not (plan.destinations[0].path / "새폴더").exists()
    assert isinstance(plan.survey, Survey)


def test_propose_rejects_target_inside_root(setup) -> None:
    """후보가 고른 폴더의 조상이어도 고른 폴더 자신이나 그 안쪽으로는 보내지 않는다."""
    plan, index = setup
    root = plan.survey.root
    plan.destinations = (*plan.destinations, Destination("상위", root.parent, ()))
    reasons = propose(
        plan,
        moves=[
            (index["report.pdf"], f"상위/{root.name}"),
            (index["photo.jpg"], f"상위/{root.name}/plain"),
        ],
        questions=[],
    )
    assert len(reasons) == 2
    assert all("고른 폴더" in r for r in reasons)
    assert plan.moves == {}


def test_answer_rejects_target_inside_root(setup) -> None:
    plan, index = setup
    root = plan.survey.root
    propose(
        plan,
        moves=[],
        questions=[
            (index["report.pdf"], "어디로?", [str(root), KEEP]),
            (index["photo.jpg"], "어디로?", [str(root / "plain"), KEEP]),
        ],
    )
    for question_id in (1, 2):
        with pytest.raises(ValueError, match="고른 폴더"):
            answer(plan, question_id, 0)
    assert plan.extra_allowed == set()
    assert plan.moves == {}
    assert open_questions(plan) == 2


@pytest.mark.parametrize("second", [1, 2], ids=["다른 보기", "그대로 두기"])
def test_reanswer_drops_stale_outside_location(setup, second: int) -> None:
    plan, index = setup
    app = index["my-app"]
    dev = plan.survey.root.parent / "dev"
    propose(plan, moves=[], questions=[(app, "코드 프로젝트는 어디로?", [str(dev), "문서", KEEP])])
    answer(plan, 1, 0)
    assert str(dev).lower() in plan.extra_allowed

    # 같은 질문에 다시 답하면 전에 고른 후보 밖 위치는 더 이상 허용하지 않는다
    answer(plan, 1, second)
    assert plan.extra_allowed == set()
    reasons = propose(plan, moves=[(index["report.pdf"], str(dev))], questions=[])
    assert any("후보 폴더 안이 아니다" in r for r in reasons)
    assert index["report.pdf"] not in plan.moves


def test_outside_location_stays_while_another_answer_uses_it(setup) -> None:
    plan, index = setup
    dev = plan.survey.root.parent / "dev"
    propose(
        plan,
        moves=[],
        questions=[
            (index["my-app"], "어디로?", [str(dev), KEEP]),
            (index["plain"], "어디로?", [str(dev), KEEP]),
        ],
    )
    answer(plan, 1, 0)
    answer(plan, 2, 0)
    answer(plan, 1, 1)
    # 2번 질문이 아직 그 위치를 고르고 있으므로 남는다
    assert plan.extra_allowed == {str(dev).lower()}
