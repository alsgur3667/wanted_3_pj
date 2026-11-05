"""파일 정리기 에이전트: FileFlow 코어를 감싸는 도구들."""

from __future__ import annotations

import json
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
    assert [s.key for s in agent.settings] == ["roots", "destinations"] and agent.settings[0].required
    assert agent.settings[1].label == "보낼 수 있는 곳" and agent.settings[1].type == "folders"
    assert not agent.settings[1].required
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


# --- 보낼 곳 제안 정리: survey_folder → propose_layout → apply_layout ---


@pytest.fixture
def layout_env(tmp_path, monkeypatch):
    """다운로드 픽스처와 가짜 기본 폴더(문서 · 사진)."""
    docs, pics = tmp_path / "home" / "docs", tmp_path / "home" / "pics"
    (docs / "notes").mkdir(parents=True)
    pics.mkdir(parents=True)
    (docs / "메모.txt").write_text("old", encoding="utf-8")  # 같은 이름 파일
    monkeypatch.setenv("FILEFLOW_KNOWN_FOLDERS", json.dumps({"문서": str(docs), "사진": str(pics)}))

    down = tmp_path / "data" / "다운로드"
    down.mkdir(parents=True)
    (down / "분기보고서.pdf").write_text("x", encoding="utf-8")
    (down / "사진.jpg").write_text("x", encoding="utf-8")
    (down / "메모.txt").write_text("new", encoding="utf-8")
    (down / ".숨김.txt").write_text("x", encoding="utf-8")
    git = down / "gitproj"
    (git / ".git").mkdir(parents=True)
    (git / "main.py").write_text("x", encoding="utf-8")
    venv = down / "venvproj"
    (venv / ".venv").mkdir(parents=True)
    (venv / ".venv" / "pyvenv.cfg").write_text("x", encoding="utf-8")
    (venv / "pyproject.toml").write_text("x", encoding="utf-8")
    prog = down / "tool"
    prog.mkdir()
    (prog / "app.exe").write_text("x", encoding="utf-8")
    (prog / "core.dll").write_text("x", encoding="utf-8")
    (down / "자료").mkdir()
    (down / "자료" / "a.txt").write_text("x", encoding="utf-8")
    ctx = ToolContext(settings={"roots": [str(tmp_path / "data")]}, state={})
    return ctx, down, docs, pics


def _index_of(survey_out: dict, name: str) -> int:
    return next(int(row[0]) for row in survey_out["table"]["rows"] if row[1] == name)


def test_layout_flow_end_to_end(layout_env):
    ctx, down, docs, pics = layout_env
    out = run("survey_folder", ctx, folder=str(down))
    plan_id = out["plan_id"]
    assert out["table"]["columns"] == ["번호", "이름", "종류", "덩어리", "수정일"]
    names = [row[1] for row in out["table"]["rows"]]
    assert ".숨김.txt" not in names and len(names) == 7
    assert plan_id in out["summary"] and "문서" in out["summary"] and "notes" in out["summary"]
    rows = {row[1]: row for row in out["table"]["rows"]}
    assert rows["gitproj"][2] == "폴더" and "코드 프로젝트" in rows["gitproj"][3]
    assert "가상환경" in rows["venvproj"][3] and "프로그램 폴더" in rows["tool"][3]
    assert rows["분기보고서.pdf"][2] == "파일" and rows["분기보고서.pdf"][3] == "-"

    def idx(name: str) -> int:
        return _index_of(out, name)

    moves = [
        {"item": idx("분기보고서.pdf"), "to": "문서"},
        {"item": idx("메모.txt"), "to": "문서"},
        {"item": idx("사진.jpg"), "to": "사진"},
        {"item": idx("gitproj"), "to": "문서/code"},
        {"item": idx("tool"), "to": "문서/programs"},
        {"item": idx("자료"), "to": "문서/notes"},
    ]
    questions = [{"item": idx("venvproj"), "text": "venvproj는 어디로?", "options": ["문서/code", "그대로 두기"]}]
    proposed = run("propose_layout", ctx, plan_id=plan_id, moves=moves, questions=questions)
    assert "거절 0개" in proposed["summary"]

    shown = preview("apply_layout", ctx, plan_id=plan_id)
    assert shown["view"]["open"] == 1 and shown["table"] is None
    with pytest.raises(ToolError, match="확인할 것이 1개 남아 있어 정리하지 않는다"):
        run("apply_layout", ctx, plan_id=plan_id)

    question_id = shown["view"]["questions"][0]["id"]
    answered = run("answer_layout", ctx, plan_id=plan_id, question=question_id, option=1)
    assert answered["view"]["open"] == 0 and answered["summary"] == answered["view"]["summary"]
    assert answered["table"] is None

    done = run("apply_layout", ctx, plan_id=plan_id)
    assert done["summary"].startswith("옮김 6개")
    assert (docs / "분기보고서.pdf").exists() and (pics / "사진.jpg").exists()
    assert (docs / "메모.txt").read_text(encoding="utf-8") == "old"
    assert (docs / "메모 (1).txt").read_text(encoding="utf-8") == "new"
    assert (docs / "code" / "gitproj" / ".git").is_dir()
    assert (docs / "programs" / "tool" / "app.exe").exists()
    assert (docs / "notes" / "자료" / "a.txt").exists()
    assert (down / "venvproj" / ".venv" / "pyvenv.cfg").exists()
    with pytest.raises(ToolError, match="만료"):
        preview("apply_layout", ctx, plan_id=plan_id)

    run("undo_last", ctx)
    for name in ["분기보고서.pdf", "사진.jpg", "메모.txt", "gitproj", "tool", "자료", "venvproj"]:
        assert (down / name).exists(), name
    assert (docs / "메모.txt").read_text(encoding="utf-8") == "old"


def test_propose_layout_reports_rejections(layout_env):
    ctx, down, docs, pics = layout_env
    out = run("survey_folder", ctx, folder=str(down))
    moves = [{"item": _index_of(out, "gitproj"), "to": "문서/코드"}, {"item": 999, "to": "문서"}]
    first = run("propose_layout", ctx, plan_id=out["plan_id"], moves=moves)
    assert "거절 2개" in first["summary"] and "ASCII" in first["summary"] and "999번" in first["summary"]
    assert "한 번 더" in first["summary"]
    second = run("propose_layout", ctx, plan_id=out["plan_id"], moves=moves)
    assert "다시 제안해도 어긴 항목은 그대로 둔다" in second["summary"]
    assert "한 번 더" not in second["summary"]


def test_propose_after_card_shown_gets_fresh_retry(layout_env):
    """카드를 보여 준 뒤 고칠 말로 다시 제안하면 다시 한 번 고칠 기회가 생긴다."""
    ctx, down, docs, pics = layout_env
    out = run("survey_folder", ctx, folder=str(down))
    plan_id = out["plan_id"]
    moves = [{"item": _index_of(out, "gitproj"), "to": "문서/코드"}]
    run("propose_layout", ctx, plan_id=plan_id, moves=moves)
    run("propose_layout", ctx, plan_id=plan_id, moves=moves)
    preview("apply_layout", ctx, plan_id=plan_id)
    assert ctx.state["layouts"][plan_id].shown is True
    again = run("propose_layout", ctx, plan_id=plan_id, moves=moves)
    assert "한 번 더" in again["summary"] and "다시 제안해도" not in again["summary"]
    assert ctx.state["layouts"][plan_id].shown is False
    last = run("propose_layout", ctx, plan_id=plan_id, moves=moves)
    assert "다시 제안해도 어긴 항목은 그대로 둔다" in last["summary"]


def test_answer_layout_errors(layout_env):
    ctx, down, docs, pics = layout_env
    out = run("survey_folder", ctx, folder=str(down))
    with pytest.raises(ToolError, match="계획이 만료됨, 다시 만들어 주세요"):
        run("answer_layout", ctx, plan_id="nope", question=1, option=0)
    with pytest.raises(ToolError, match="1번 질문이 없다"):
        run("answer_layout", ctx, plan_id=out["plan_id"], question=1, option=0)


def test_survey_folder_outside_roots(layout_env, tmp_path):
    ctx, *_ = layout_env
    with pytest.raises(ToolError, match="설정한 폴더 밖"):
        run("survey_folder", ctx, folder=str(tmp_path / "home"))


def test_survey_uses_destinations_setting(layout_env, tmp_path, monkeypatch):
    ctx, down, *_ = layout_env
    monkeypatch.setenv("FILEFLOW_KNOWN_FOLDERS", json.dumps({"문서": "Z:/없는/문서"}))
    dev = tmp_path / "dev"
    dev.mkdir()
    ctx.settings["destinations"] = [str(dev)]
    out = run("survey_folder", ctx, folder=str(down))
    assert str(dev.resolve()) in out["summary"]


def test_survey_no_destination_same_drive(layout_env, monkeypatch):
    ctx, down, *_ = layout_env
    monkeypatch.setenv("FILEFLOW_KNOWN_FOLDERS", json.dumps({"문서": "Z:/없는/문서", "사진": "Y:/사진"}))
    ctx.settings["destinations"] = ["Z:/dev"]
    with pytest.raises(ToolError) as e:
        run("survey_folder", ctx, folder=str(down))
    assert str(e.value) == "같은 드라이브에 보낼 곳이 없어요. 설정의 보낼 수 있는 곳에 이 드라이브의 폴더를 추가해 주세요"


def test_apply_layout_rechecks(layout_env, tmp_path):
    ctx, down, docs, pics = layout_env
    out = run("survey_folder", ctx, folder=str(down))
    pdf, jpg = _index_of(out, "분기보고서.pdf"), _index_of(out, "사진.jpg")
    run("propose_layout", ctx, plan_id=out["plan_id"], moves=[{"item": pdf, "to": "문서"}, {"item": jpg, "to": "사진"}])
    elsewhere = tmp_path / "elsewhere"
    ctx.state["layouts"][out["plan_id"]].moves[jpg] = elsewhere
    done = run("apply_layout", ctx, plan_id=out["plan_id"])
    assert done["summary"].startswith("옮김 1개")
    assert (docs / "분기보고서.pdf").exists() and (down / "사진.jpg").exists()
    assert not elsewhere.exists()
    reasons = [row for row in done["table"]["rows"] if row[0] == "사진.jpg"]
    assert reasons and "후보 폴더 안이 아니다" in reasons[0][2]


def test_agent_tools_registered():
    names = {s.name: s for s in REG.agents["fileflow"].tool_specs()}
    old = ["find_files", "plan_organize", "apply_plan", "undo_last", "index_files", "search_content", "index_status"]
    new = ["survey_folder", "propose_layout", "answer_layout", "apply_layout"]
    assert set(old + new) <= set(names)
    assert {n: names[n].requires_approval for n in new} == {
        "survey_folder": False, "propose_layout": False, "answer_layout": False, "apply_layout": True,
    }
    assert names["apply_layout"].preview is not None


def test_propose_schema_inlined():
    params = spec("propose_layout").parameters
    text = json.dumps(params)
    assert "$ref" not in text and "$defs" not in text
    item = params["properties"]["moves"]["items"]
    assert item["type"] == "object" and set(item["properties"]) == {"item", "to"}
    question = params["properties"]["questions"]["items"]
    assert question["properties"]["options"]["type"] == "array"


def test_files_prompt_and_answer_tool_rules() -> None:
    """후보 밖 새 위치는 질문 보기로만, answer_layout은 매니저가 부르지 않는다(설계 4.2 · 4.4)."""
    host = Path(__file__).parent.parent
    prompt = (host / "prompts" / "nodes" / "files" / "prompt.md").read_text(encoding="utf-8")
    assert "후보 밖 새 위치는 질문의 보기로만 제안한다" in prompt
    # 고칠 말은 승인 카드의 거절에 실려 같은 단계로 온다(설계 4.1 · 8)
    assert "승인 카드가 거절되면 되돌리기(undo_last)를 부르지 않는다." in prompt
    assert ("거절 결과에 고쳐 달라는 말이 있으면 같은 plan_id로 propose_layout을 다시 불러 반영한 뒤 "
            "apply_layout으로 새 카드를 연다.") in prompt
    source = (host / "agents" / "fileflow" / "agent.py").read_text(encoding="utf-8")
    start = source.index("def answer_layout(")
    docstring = source[start:source.index('"""', source.index('"""', start) + 3)]
    assert "매니저는 부르지 않는다" in docstring
