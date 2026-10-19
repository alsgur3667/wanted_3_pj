"""파일 정리기 에이전트: FileFlow 코어를 감싸는 도구들."""

from __future__ import annotations

from pathlib import Path

import pytest

from agent_host.registry import load_agents
from agent_host.spec import ToolContext, ToolError

HOST = Path(__file__).resolve().parent.parent
REG = load_agents(HOST / "agents")


def spec(name: str):
    return REG.find_tool(f"fileflow__{name}")[1]


def run(name: str, ctx: ToolContext, **kwargs) -> dict:
    s = spec(name)
    return s.func(ctx, **dict(s.args_model(**kwargs)))


def preview(name: str, ctx: ToolContext, **kwargs) -> dict:
    s = spec(name)
    return s.preview(ctx, **dict(s.args_model(**kwargs)))


@pytest.fixture
def root(tmp_path) -> Path:
    base = tmp_path / "data"
    (base / "다운로드").mkdir(parents=True)
    for name in ["2024_분기보고서.pdf", "사진.jpg", "노래.mp3", "메모.txt"]:
        (base / "다운로드" / name).write_text("x", encoding="utf-8")
    return base


@pytest.fixture
def ctx(root) -> ToolContext:
    return ToolContext(settings={"roots": [str(root)]}, state={})


def test_레지스트리가_실제_fileflow_에이전트를_등록한다():
    assert "fileflow" in REG.agents and REG.failures == {}
    agent = REG.agents["fileflow"]
    assert agent.name == "파일 정리기"
    assert [s.key for s in agent.settings] == ["roots"] and agent.settings[0].required
    assert spec("apply_plan").requires_approval and spec("undo_last").requires_approval
    assert not spec("find_files").requires_approval and not spec("plan_organize").requires_approval


def test_이름_조각으로_찾는다(ctx):
    out = run("find_files", ctx, query="보고 2024")
    assert [row[0] for row in out["table"]["rows"]] == ["2024_분기보고서.pdf"]
    assert out["table"]["columns"] == ["이름", "폴더", "크기", "수정일", "경로"]


def test_종류로_거른다(ctx):
    out = run("find_files", ctx, query="", categories=["Audio"])
    assert [row[0] for row in out["table"]["rows"]] == ["노래.mp3"]


def test_limit만큼만_돌려준다(ctx, root):
    for i in range(30):
        (root / f"견적서_{i:02}.pdf").write_text("x", encoding="utf-8")
    out = run("find_files", ctx, query="견적서", limit=5)
    assert len(out["table"]["rows"]) == 5
    assert "30개 중 5개" in out["summary"]


def test_찾기는_처음_한_번만_스캔한다(ctx, root):
    run("find_files", ctx, query="노래")
    (root / "새노래.mp3").write_text("x", encoding="utf-8")
    out = run("find_files", ctx, query="노래")
    assert len(out["table"]["rows"]) == 1


def test_계획_승인_실행_되돌리기_끝까지(ctx, root):
    folder = root / "다운로드"
    plan = run("plan_organize", ctx, folder=str(folder))
    plan_id = plan["plan_id"]
    assert "4" in plan["summary"]

    shown = preview("apply_plan", ctx, plan_id=plan_id)
    assert shown["summary"].startswith("4개 이동")

    done = run("apply_plan", ctx, plan_id=plan_id)
    assert "4" in done["summary"]
    assert (folder / "Documents" / "2024_분기보고서.pdf").exists()
    assert not (folder / "2024_분기보고서.pdf").exists()

    assert "4" in preview("undo_last", ctx)["summary"]
    run("undo_last", ctx)
    assert (folder / "2024_분기보고서.pdf").exists()


def test_같은_계획은_두_번_실행되지_않는다(ctx, root):
    plan_id = run("plan_organize", ctx, folder=str(root / "다운로드"))["plan_id"]
    run("apply_plan", ctx, plan_id=plan_id)
    with pytest.raises(ToolError, match="만료"):
        run("apply_plan", ctx, plan_id=plan_id)
    with pytest.raises(ToolError, match="만료"):
        preview("apply_plan", ctx, plan_id=plan_id)


def test_설정_폴더_밖은_거부한다(ctx, tmp_path):
    sibling = tmp_path / "data2"
    sibling.mkdir()
    with pytest.raises(ToolError, match="설정한 폴더 밖"):
        run("plan_organize", ctx, folder=str(sibling))


def test_대소문자만_다른_경로는_허용한다(ctx, root):
    out = run("plan_organize", ctx, folder=str(root / "다운로드").upper())
    assert out["plan_id"]


def test_제외한_파일은_옮기지_않는다(ctx, root):
    folder = root / "다운로드"
    plan_id = run("plan_organize", ctx, folder=str(folder))["plan_id"]
    assert preview("apply_plan", ctx, plan_id=plan_id, exclude=[str(folder / "메모.txt")])["summary"].startswith(
        "3개 이동"
    )
    run("apply_plan", ctx, plan_id=plan_id, exclude=[str(folder / "메모.txt")])
    assert (folder / "메모.txt").exists()


def test_되돌릴_게_없으면_ToolError(ctx):
    with pytest.raises(ToolError, match="되돌릴 정리가 없다"):
        preview("undo_last", ctx)
    with pytest.raises(ToolError, match="되돌릴 정리가 없다"):
        run("undo_last", ctx)


def test_에이전트_코드에_삭제와_덮어쓰기_API가_없다():
    forbidden = [
        "os.remove", "os.unlink", ".unlink(", "shutil.rmtree", "os.rmdir", "os.removedirs",
        "send2trash", "shutil.move", "os.replace", "copy_function", ".rename(", ".write_",
    ]
    offenders = []
    for path in (HOST / "agents" / "fileflow").rglob("*.py"):
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            code = line.split("#", 1)[0]
            offenders += [f"{path.name}:{n} {p}" for p in forbidden if p in code]
    assert not offenders, offenders


def test_정리한_뒤_찾기는_새_위치를_보여준다(ctx, root):
    assert run("find_files", ctx, query="보고")["table"]["rows"][0][1] == "다운로드"
    plan_id = run("plan_organize", ctx, folder=str(root / "다운로드"))["plan_id"]
    run("apply_plan", ctx, plan_id=plan_id)
    assert run("find_files", ctx, query="보고")["table"]["rows"][0][1] == str(Path("다운로드") / "Documents")
    run("undo_last", ctx)
    assert run("find_files", ctx, query="보고")["table"]["rows"][0][1] == "다운로드"


def test_제외는_표에_보인_상대_경로로도_된다(ctx, root):
    folder = root / "다운로드"
    plan_id = run("plan_organize", ctx, folder=str(folder))["plan_id"]
    assert preview("apply_plan", ctx, plan_id=plan_id, exclude=["메모.txt"])["summary"].startswith("3개 이동")
    run("apply_plan", ctx, plan_id=plan_id, exclude=["메모.txt"])
    assert (folder / "메모.txt").exists()


def test_계획에_없는_제외_항목은_알린다(ctx, root):
    plan_id = run("plan_organize", ctx, folder=str(root / "다운로드"))["plan_id"]
    with pytest.raises(ToolError, match="계획에 없는 파일"):
        preview("apply_plan", ctx, plan_id=plan_id, exclude=["없는파일.txt"])
    with pytest.raises(ToolError, match="계획에 없는 파일"):
        run("apply_plan", ctx, plan_id=plan_id, exclude=["없는파일.txt"])
    assert run("apply_plan", ctx, plan_id=plan_id)["summary"].startswith("옮김 4개")  # 잘못된 요청이 계획을 없애지 않는다
