"""매니저 지시문 페이지 — LLM 이 실제로 받은 지시문 · 도구 설명과 돌려준 답을 녹화해 단계 카드 페이지로 만든다.

    python docs/flow/prompts/build/build_prompt_viewer.py                    질문 세트를 녹화하고 페이지까지(유료 API 를 부른다)
    python docs/flow/prompts/build/build_prompt_viewer.py --build-only       가장 최근 녹화로 페이지만 다시
    python docs/flow/prompts/build/build_prompt_viewer.py --only S1-1:scenario,P-status-2:non_dev   일부만 다시 녹화(나머지는 최근 녹화에서)

결과
- docs/flow/prompts/recordings/<날짜-시각>-<label>.json   녹화 원본. 실행마다 새 파일(지시문을 고치기 전 · 뒤 비교용)
- docs/flow/prompts/manager-prompts.html                  페이지(최신본, 덮어씀)
- 페이지의 «활용하는 모델» 표는 docs/flow/prompts/models.yaml, «눈에 띈 것 · 다음 작업»은 notes.yaml 에서 읽는다(팀이 고친다)

모델: run_scenarios.py 와 같다(SCENARIO_API_KEY · SCENARIO_MODEL · SCENARIO_BASE_URL · SCENARIO_REASONING_EFFORT).
호스트를 프로세스 안에서 띄우고 가짜 GitHub(시연 저장소)를 쓴다. OCR · STT 결과는 시나리오에 적어 둔 값을 쓴다.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]   # docs/flow/prompts/build → 저장소 맨 위
HOST = ROOT / "host"
OUT_DIR = ROOT / "docs" / "flow" / "prompts"
TEMPLATE = Path(__file__).with_name("template.html")
TOKENS = ROOT / "docs" / "flow" / "shared" / "tokens.css"   # 세 페이지 공통 글꼴 · 색(docs/flow/DESIGN.md)
sys.path.insert(0, str(ROOT / "scripts"))   # eval_roles · run_scenarios(측정 코드)를 같이 쓴다
sys.path.insert(0, str(HOST))

# 녹화할 질문: (질문 ID, 직군 또는 scenario, 왼쪽 목록 이름). role-pairs(pairs.yaml) 또는 시나리오(docs/tests/scenarios)
QUESTIONS = [
    ("P-status-2", "dev", "진행 답변"), ("P-status-2", "non_dev", "진행 답변"), ("P-change-1", "non_dev", "통역"),
    ("P-explain-3", "non_dev", "통역"), ("P-report-2", "report", "진행 보고"), ("S1-1", "scenario", "요청 정리 · 캡처"),
    ("P-request-1", "non_dev", "요청 정리 · 글"), ("S2-audio-01", "scenario", "회의 정리 · 녹음"),
    ("P-meeting-1", "non_dev", "회의 정리 · 글 메모"), ("P-chat-1", "non_dev", "일반 대화"),
    ("P-scope-1", "non_dev", "범위 안내"), ("P-unclear-1", "non_dev", "되묻기"),
]
# 질문(ID, 직군) → 서비스 전체 흐름 페이지(docs/flow/service-explained)의 상황. 그 페이지 주소 «#flow/상황/직군»으로 연다
FLOW_SCENE = {("P-status-2", "dev"): "status-pr", ("P-status-2", "non_dev"): "status-pr", ("P-change-1", "non_dev"): "change",
              ("P-explain-3", "non_dev"): "change", ("P-report-2", "report"): "report", ("S1-1", "scenario"): "request-image",
              ("P-request-1", "non_dev"): "request-new", ("S2-audio-01", "scenario"): "meeting-audio",
              ("P-meeting-1", "non_dev"): "meeting-memo", ("P-chat-1", "non_dev"): "chat", ("P-scope-1", "non_dev"): "out_of_scope",
              ("P-unclear-1", "non_dev"): "unclear"}
TOOL_KO = {"tracker__list_tasks": "이슈 목록 보기", "tracker__list_pulls": "열린 PR 보기", "tracker__search_tasks": "이슈 찾기",
           "tracker__create_task": "이슈 만들기", "tracker__send_progress_report": "진행 보고 보내기",
           "tracker__save_minutes": "글 회의록 남기기", "tracker__draft_minutes": "회의록 · 할 일 남기기"}
WRITES = {"tracker__create_task", "tracker__send_progress_report", "tracker__save_minutes", "tracker__draft_minutes"}
ROLE_KO = {"dev": "개발자", "non_dev": "비개발자"}
RELATED = "관련 항목(작업 도구에서 찾음):"


def presets():
    from agent_host.presets import load_presets

    return load_presets(HOST / "prompts" / "presets", known_agents={"fileflow", "tracker"})


def _nodes():
    from agent_host.flow import NODES

    return NODES


def layers(system: str):
    """노드 호출의 시스템 지시문을 직군 말투 · 팀 맥락 · 노드 지시문으로 나눈다."""
    preset = next((p for p in presets().values() if system.startswith(p.system_prompt)), None)
    node = next((n for n in _nodes().values() if n.prompt in system), None)
    rest = system[len(preset.system_prompt):] if preset else system
    context = rest.split(node.prompt)[0].strip() if node else rest.strip()
    return preset, context, node


def result_text(content: str | None) -> str:
    try:
        d = json.loads(content)
    except (TypeError, ValueError):
        return content or ""
    lines = [("성공 — " if d.get("ok") else "실패 — ") + (d.get("summary") or "")]
    t = d.get("table")
    if t:
        lines += ["", " | ".join(t["columns"])] + [" | ".join(map(str, r)) for r in t["rows"]]
    return "\n".join(lines)


def _pretty(raw: str) -> str:
    try:
        return json.dumps(json.loads(raw or "{}"), ensure_ascii=False, indent=1)
    except ValueError:
        return raw


def who_of(entry: dict) -> str:
    sp = entry["speaker"]
    return f"{ROLE_KO.get(sp['role'], sp['role'])} {sp['name']}" + (f"({sp['title']})" if sp["role"] == "non_dev" else "")


def _card(who, kind, title, sub, does, **kw):
    return {"who": who, "kind": kind, "title": title, "sub": sub, "does": does, **kw}


def _llm_step(c: dict, prev_len: int) -> tuple[dict, int]:
    task, msgs = c["task"] or "", c["messages"]
    system = msgs[0]["content"] if msgs and msgs[0]["role"] == "system" else ""
    if task == "flow/classify":
        kind, title, sub = "AI · LLM — 의도 분류", "어떤 일인지 고른다", "9가지 중 하나 + 확신도, JSON 으로만"
        does = "LLM 에게 도구 없이 짧은 전용 지시문 하나만 준다. 확신도가 0.6 보다 낮거나 형식이 깨지면 코드가 «되묻기»로 보낸다."
        layer, new = ["의도 분류 지시문"], msgs[1:]
    elif task == "flow/missing":
        kind, title, sub = "AI · LLM — 빠진 정보 확인", "빠진 정보가 있는지 본다", "버그: 기기 · 재현 · 빈도 / 기능: 바라는 모습 · 화면"
        does = "요청일 때만, 한 대화에 한 번. 빠졌으면 코드가 정해 둔 질문 문장으로 두 가지까지 되묻고 이번 턴을 끝낸다."
        layer, new = ["빠진 정보 확인 지시문"], msgs[1:]
    else:
        preset, _, node = layers(system)
        kind = f"AI · LLM — {node.name if node else '노드'} 노드"
        first = task.startswith("node/")
        title = "답을 쓰거나 도구를 부른다" if first else "도구 결과를 읽고 이어 간다"
        tools = [TOOL_KO.get(t["name"], t["name"]) for t in c["tools"]]
        sub = ("쓸 수 있는 도구: " + ", ".join(tools)) if tools else "도구 없이 글로만 답"
        does = ("이 노드의 지시문과 쓸 수 있는 도구만 받는다. 도구를 부르면 코드가 실행하고, 결과를 들고 LLM 을 다시 부른다." if first
                else "앞 도구의 결과를 받아 다음 도구를 부르거나, 도구 없이 마지막 답을 쓴다. 마지막 답은 그대로 사용자에게 간다.")
        layer = [f"직군 말투({preset.name})" if preset else "직군 말투", "팀 맥락",
                 f"노드 지시문({node.label})" if node else "노드 지시문", "공통 규칙"]
        new = msgs[prev_len:] if prev_len else msgs[1:]
        prev_len = len(msgs)
    got = [["사람의 말(첨부에서 읽은 글자 포함)", m["content"]] if m["role"] == "user"
           else ["도구 결과(LLM 이 받은 그대로)", result_text(m["content"])] for m in new if m["role"] in ("user", "tool")]
    out = ([["LLM 이 쓴 글", c["out_text"]]] if c["out_text"] else []) + [
        [f"LLM 이 부른 도구: {TOOL_KO.get(oc['name'], oc['name'])}", _pretty(oc["arguments"])] for oc in c["out_calls"]]
    return _card("ai", kind, title, sub, does, layers=layer, system=system, got=got, out=out), prev_len


def steps_of(entry: dict) -> list[dict]:
    """녹화 한 건 → 단계 카드. 사람 · 코드 · AI(역할: OCR · STT · LLM 의도 분류 · 빠진 정보 · 노드)."""
    text = entry["turns"][0]
    attach = "캡처 붙임 · " if entry.get("images") else "녹음 붙임 · " if entry.get("audio") else ""
    steps = [_card("human", "사람", "말을 보낸다", attach + text[:34], f"{who_of(entry)}가 앱에서 @매니저에게 보낸 말이다.",
                   blocks=[["보낸 말", text]])]
    for i, read in enumerate(entry.get("images") or [], 1):
        steps.append(_card("ai", "AI · OCR", "캡처 속 글자를 읽는다", "내 PC 에서 실행 · 캡처는 밖으로 안 나감",
                           "OCR 모델이 캡처 이미지에서 글자를 읽는다. LLM 은 그림을 보지 않고, 이렇게 읽은 글자만 받는다.",
                           blocks=[[f"읽은 글자(캡처 {i})", read]]))
    if entry.get("audio"):
        lines = "\n".join(f"[{i // 2:02d}:{30 * (i % 2):02d}] {t}" for i, t in enumerate(entry["audio"]))
        steps.append(_card("ai", "AI · STT (+ 화자 구분)", "녹음을 받아쓴다", "팀 서버에서 실행 · 받아쓴 뒤 녹음은 지움",
                           "화자 구분 모델이 누가 언제 말했는지 경계를 찾고, STT 모델이 구간마다 글로 받아쓴다. [분:초] 시각이 붙는다. "
                           "녹음이 붙으면 의도 분류를 건너뛰고 바로 회의 정리로 간다.", blocks=[["받아쓴 글", lines]]))
    cards = list(entry.get("cards") or [])
    calls, prev_len = entry["calls"], 0
    for idx, c in enumerate(calls):
        user0 = next((m["content"] for m in c["messages"] if m["role"] == "user"), "") or ""
        if c["task"] == "flow/classify" and RELATED in user0:
            steps.append(_card("code", "코드 · 조회", "관련 항목을 찾는다", "작업 도구 최근 이슈 100개 · 낱말 맞추기",
                               "LLM 을 부르기 전에 코드가 작업 도구에서 말과 낱말이 겹치는 이슈를 3개까지 찾는다. 모델은 쓰지 않는다. "
                               "찾은 것은 의도 분류에 참고로 넘기고, 되물을 때 «비슷한 항목»으로 보여 준다.",
                               blocks=[["찾은 항목(본문 앞부분 포함)", user0.split(RELATED, 1)[1].strip()]]))
        step, prev_len = _llm_step(c, prev_len)
        steps.append(step)
        nxt = calls[idx + 1]["messages"] if idx + 1 < len(calls) else []
        last_ai = max((i for i, m in enumerate(nxt) if m["role"] == "assistant"), default=-1)
        results = [m["content"] for m in nxt[last_ai + 1:] if m["role"] == "tool"]   # 이번 호출이 부른 도구의 결과(순서대로)
        for j, oc in enumerate(c["out_calls"]):
            name = TOOL_KO.get(oc["name"], oc["name"])
            res = results[j] if j < len(results) else None
            ok = res is not None and json.loads(res).get("ok")
            writes = oc["name"] in WRITES
            if writes and ok and cards:
                steps.append(_card("human", "사람 · 승인", "승인 카드에서 승인한다", "무엇을 어디에 남길지 미리 보고 결정",
                                   "기록을 남기는 도구는 사람이 승인해야 실행된다(녹화에서는 작업 도구 카드를 자동 승인).",
                                   blocks=[["승인 카드(사람이 본 것)", cards.pop(0)]]))
            extra = " 회의록은 코드(minutes.py)가 근거 · 이름 · 담당 · 중복을 확인해 만든다." if oc["name"] == "tracker__draft_minutes" else ""
            if ok or res is None:
                steps.append(_card("code", "코드 · " + ("기록" if writes else "조회"), name, "작업 도구(녹화는 시험용 가짜 GitHub)",
                                   "코드가 도구를 실행하고 결과를 대화 기록에 붙인다. 모델은 쓰지 않는다." + extra,
                                   blocks=[["결과", result_text(res) if res else "(기록 없음)"]]))
            else:
                steps.append(_card("code", "코드 · 검사", f"{name} — 돌려보냄", "실행하지 않고 이유를 LLM 에 돌려줌",
                                   "코드 검사에 걸려 실행하지 않았다. LLM 은 다음 호출에서 이 이유를 읽고 고쳐 다시 부른다.",
                                   blocks=[["돌려보낸 이유", result_text(res)]]))
    asked = (entry.get("trace") or {}).get("result") == "asked"
    steps.append(_card("code", "코드 · 끝", "되묻는 질문을 보낸다" if asked else "앱에 답이 보인다",
                       "코드가 정해 둔 질문 문장" if asked else "마지막 LLM 글을 그대로",
                       "빠진 정보를 묻는 문장은 LLM 이 아니라 코드에 고정돼 있다. 사용자가 답하면 처음부터 다시 흐른다." if asked
                       else "도구를 부르지 않은 마지막 LLM 글이 그대로 사용자에게 간다. 따로 다듬는 단계는 없다.",
                       blocks=[["사람이 받은 것", entry.get("reply", "")]]))
    return steps


def _prompts(context_example: str) -> list[dict]:
    from agent_host.flow import CLASSIFY_PROMPT, COMMON, MISSING_PROMPT

    p = presets()
    four = "네 겹 지시문(노드의 LLM)"
    return [
        {"group": four, "name": "① 직군 말투 — 개발자", "where": "host/prompts/presets/dev.yaml", "text": p["dev"].system_prompt},
        {"group": four, "name": "① 직군 말투 — 비개발자", "where": "host/prompts/presets/non_dev.yaml", "text": p["non_dev"].system_prompt},
        {"group": four, "name": "② 팀 맥락(녹화의 한 예)", "where": "host/prompts/team_context/sentences.yaml + 프로젝트 설정", "text": context_example},
        *[{"group": four, "name": f"③ 노드 — {n.name}", "where": f"host/prompts/nodes/{n.id}/prompt.md · {n.label}",
           "text": n.prompt.replace(COMMON, "").strip()} for n in _nodes().values()],
        {"group": four, "name": "④ 공통 규칙", "where": "host/prompts/common.md(모든 노드 끝)", "text": COMMON},
        {"group": "노드 앞 LLM", "name": "의도 분류", "where": "host/prompts/classify/prompt.md", "text": CLASSIFY_PROMPT},
        {"group": "노드 앞 LLM", "name": "빠진 정보 확인", "where": "host/prompts/missing/prompt.md", "text": MISSING_PROMPT},
    ]


def page_data(recording: dict, conf_dir: Path) -> dict:
    import yaml

    labels = {(q, r): label for q, r, label in QUESTIONS}
    questions, tools_all, context = [], {}, ""
    for e in recording["entries"]:
        st = steps_of(e)
        roles = [s["kind"].split(" — ")[0].replace("AI · ", "") for s in st if s["who"] == "ai"]
        node = (e.get("trace") or {}).get("node")
        scene = FLOW_SCENE.get((e["id"], e["role"]))
        flow = f"{scene}/{ {'report': 'dev', 'scenario': 'non_dev'}.get(e['role'], e['role'])}" if scene else ""   # 진행 보고는 개발자가 말한다
        questions.append({"id": f"{e['id']}-{e['role']}", "flow": flow, "who": who_of(e), "text": e["turns"][0], "steps": st,
                          "node": labels.get((e["id"], e["role"]), _nodes()[node].name if node in _nodes() else ""),
                          "count": " · ".join(f"{x} {roles.count(x)}번" for x in dict.fromkeys(roles))})
        for c in e["calls"]:
            for t in c["tools"]:
                tools_all.setdefault(t["name"], t)
            if not context and (c["task"] or "").startswith("node/"):
                context = layers(c["messages"][0]["content"])[1]
    outputs = [{"name": TOOL_KO[n], "where": f"host/agents/tracker/agent.py · {n}", "text": tools_all[n]["description"]}
               for n in ("tracker__create_task", "tracker__send_progress_report", "tracker__draft_minutes", "tracker__save_minutes")
               if n in tools_all]
    read = lambda name, empty: (yaml.safe_load((conf_dir / name).read_text(encoding="utf-8")) if (conf_dir / name).exists() else empty)  # noqa: E731
    notes = read("notes.yaml", {}) or {}
    return {"meta": recording["meta"], "models": read("models.yaml", []) or [], "questions": questions,
            "prompts": _prompts(context), "outputs": outputs, "findings": notes.get("findings") or [],
            "nexts": notes.get("nexts") or [], "recommend": notes.get("recommend") or ""}


def build_page(recording: dict, out: Path, conf_dir: Path = OUT_DIR) -> Path:
    blob = json.dumps(page_data(recording, conf_dir), ensure_ascii=False).replace("</", "<\\/")
    out.parent.mkdir(parents=True, exist_ok=True)
    page = TEMPLATE.read_text(encoding="utf-8").replace("/*TOKENS*/", TOKENS.read_text(encoding="utf-8"))
    out.write_text(page.replace("/*DATA*/", blob), encoding="utf-8", newline="\n")   # 줄 끝을 LF 로(다시 만들 때 줄 끝만 바뀌지 않게)
    return out


def recording_meta(label: str, model: str | None, base_url: str | None, effort: str | None) -> dict:
    """녹화에 남기는 조건. 키는 남기지 않는다."""
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "status", "--porcelain", "host"], cwd=ROOT, capture_output=True, text=True).stdout.strip())
    except OSError:
        commit, dirty = "", False
    return {"label": label, "at": datetime.now().strftime("%Y-%m-%d-%H%M"), "model": model, "base_url": base_url or "openai",
            "reasoning_effort": effort, "commit": commit + ("+수정 중" if dirty else "")}


def latest_recording(folder: Path) -> Path | None:
    files = sorted(folder.glob("*.json"))
    return files[-1] if files else None


def _record(picks: list[tuple[str, str]], llm_factory) -> list[dict]:
    """질문마다 호스트를 띄워 한 번 돌리고, LLM 호출을 모두 기록한다."""
    import eval_roles as er
    import run_scenarios as rs
    import scenarios as scmod
    from agent_host.llm import TurnEnd

    items = {i["id"]: i for i in er.load()}
    raw = {x["id"]: x for x in scmod.load()[0]}
    out = []
    for qid, role in picks:
        log: list[dict] = []
        inner = llm_factory()

        class Recording:
            async def stream(self, messages, tools, meta=None):
                end = None
                async for part in inner.stream(messages, tools, meta):
                    if isinstance(part, TurnEnd):
                        end = part
                    yield part
                log.append({"task": (meta or {}).get("task"),
                            "messages": [{k: m.get(k) for k in ("role", "content", "tool_calls", "tool_call_id")} for m in messages],
                            "tools": [{"name": t["function"]["name"], "description": t["function"]["description"],
                                       "parameters": t["function"]["parameters"]} for t in tools],
                            "out_text": end.text if end else "",
                            "out_calls": [{"name": c.name, "arguments": c.arguments} for c in (end.tool_calls if end else [])]})

        sc = raw[qid] if role == "scenario" else er.scenario_for(items[qid], role)
        run = rs.run_one(sc, Recording(), "nodes")
        out.append({"id": qid, "role": role, "speaker": sc["account"], "turns": sc["turns"], "calls": log,
                    "reply": run["reply"], "cards": run["cards"], "trace": run["trace"],
                    "images": [i.get("text", "") for i in sc.get("images") or []], "audio": (sc.get("audio") or {}).get("transcript")})
        print(f"녹화 {qid} {role}: LLM {len(log)}번", flush=True)
    return out


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", default="questions")
    ap.add_argument("--build-only", action="store_true", help="녹화하지 않고 가장 최근 녹화로 페이지만")
    ap.add_argument("--from", dest="source", default="", help="이 녹화 파일로 페이지를 만든다")
    ap.add_argument("--only", default="", help="일부만 다시 녹화(«ID:직군»을 쉼표로). 나머지는 최근 녹화에서 가져온다")
    a = ap.parse_args(argv)
    rec_dir = OUT_DIR / "recordings"
    if a.build_only or a.source:
        src = Path(a.source) if a.source else latest_recording(rec_dir)
        if not src:
            print("녹화가 없다. 먼저 녹화한다: python docs/flow/prompts/build/build_prompt_viewer.py")
            return 2
        print(build_page(json.loads(src.read_text(encoding="utf-8")), OUT_DIR / "manager-prompts.html"))
        return 0
    from agent_host.llm import OpenAILLM

    base = os.environ.get("SCENARIO_BASE_URL") or os.environ.get("OPENAI_BASE_URL") or None
    key = os.environ.get("SCENARIO_API_KEY") or os.environ.get("OPENAI_API_KEY")
    model = os.environ.get("SCENARIO_MODEL") or os.environ.get("OPENAI_MODEL")
    effort = os.environ.get("SCENARIO_REASONING_EFFORT") or os.environ.get("OPENAI_REASONING_EFFORT") or None
    if not key or not model:
        print("SCENARIO_API_KEY · SCENARIO_MODEL(또는 OPENAI_*)를 넣어 주세요")
        return 2
    picks = [tuple(x.split(":")) for x in a.only.split(",") if x] or [(q, r) for q, r, _ in QUESTIONS]
    entries = _record(picks, lambda: OpenAILLM(key, model, base, effort))
    if a.only:   # 나머지는 최근 녹화에서 가져와 순서를 지킨다
        prev = latest_recording(rec_dir)
        old = {(e["id"], e["role"]): e for e in (json.loads(prev.read_text(encoding="utf-8"))["entries"] if prev else [])}
        old.update({(e["id"], e["role"]): e for e in entries})
        entries = [old[(q, r)] for q, r, _ in QUESTIONS if (q, r) in old]
    recording = {"meta": recording_meta(a.label, model, base, effort), "entries": entries}
    rec_dir.mkdir(parents=True, exist_ok=True)
    path = rec_dir / f"{recording['meta']['at']}-{a.label}.json"
    path.write_text(json.dumps(recording, ensure_ascii=False, indent=1), encoding="utf-8")
    print("녹화:", path)
    print("페이지:", build_page(recording, OUT_DIR / "manager-prompts.html"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
