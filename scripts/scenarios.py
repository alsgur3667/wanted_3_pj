"""시나리오 세트 읽기 · 형식 검사 (설계: docs/superpowers/specs/2026-10-26-core-flow-design.md «시나리오 · 자동 채점»).

    python scripts/scenarios.py            docs/tests/scenarios 를 검사하고 덮지 못한 노드 · 상황을 보여 준다
    python scripts/scenarios.py --write-doc  docs/testing/scenarios.md 의 시나리오 표를 YAML 에서 다시 만든다

시나리오 한 개(YAML 목록의 한 항목):
  id · title · account{id, name, role(dev|non_dev), title} · situation · turns[말 …]
  · expect{intent, node, approval, result(선택: ok · asked · error · silent · denied · failed)}
  · must[답 · 도구 인자에 들어가야 할 말] · forbid[나오면 안 되는 말] · human_check(사람이 볼 것) · tags(선택)
  · channel(선택: 요청 · 회의 · 개발 · 진행 · 팀 채팅 · 내 대화) · model(선택: off = 모델 서버가 꺼진 상태)
  · tracker(선택: demo = 시연 저장소와 같은 이슈 · PR, 또는 {issues: [{number, title, state?, body?} …]})
  · images(선택: [{file: 저장소 안 캡처 경로, text: 이미지 속 글자}] — 실행기는 OCR 대신 이 글자를 쓴다)
  · audio(선택: {name: 녹음 이름, transcript: [30초 조각마다 받아쓴 글 …]} — 실행기는 STT 대신 이 글을 쓴다.
    «(확인 필요)»로 시작하는 조각은 받아쓰기가 실패한 것으로 친다. 첫 턴에 녹음을 붙인다)
의도 · 노드 이름은 호스트 흐름(host/agent_host/flow.py)과 같다. 기대 결과는 팀이 정한다.
"""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DIR = ROOT / "docs" / "tests" / "scenarios"

# 의도 → 노드. 호스트 흐름은 의도마다 같은 이름의 노드가 하나씩 있다
INTENT_NODE = {i: i for i in ("request", "status", "change", "report", "files", "meeting", "out_of_scope", "chat",
                              "unclear")}
NODES = sorted(set(INTENT_NODE.values()))
SITUATIONS = {
    "bug": "버그 신고", "request": "기능 · 디자인 요청", "change": "정한 결정 바꾸기", "explain": "기술 설명 요청",
    "misunderstanding": "말이 모호함", "status": "진행 문의", "progress": "진행 보고 보내기", "meeting": "회의 정리",
    "files": "파일 정리", "advice": "조언 · 일반 질문", "out_of_scope": "범위 밖 요청", "error": "모델 서버 꺼짐",
    "team_chat": "팀 채팅(@매니저 없음)",
}
CHANNELS = {"요청", "회의", "개발", "진행", "팀 채팅", "내 대화"}
RESULTS = {"ok", "asked", "error", "silent", "denied", "failed"}
ROLES = {"dev", "non_dev"}
# channel 을 적지 않으면 상황으로 정한다(실행기와 문서 표가 같이 쓴다)
SITUATION_CHANNEL = {"progress": "개발", "meeting": "회의", "team_chat": "팀 채팅", "files": "내 대화"}
DOC = ROOT / "docs" / "testing" / "scenarios.md"
TABLE_START = "<!-- 시나리오 표: python scripts/scenarios.py --write-doc 가 docs/tests/scenarios/*.yaml 에서 만든다. 손으로 고치지 않는다 -->"
TABLE_END = "<!-- 시나리오 표 끝 -->"


def channel_of(item: dict) -> str:
    return item.get("channel") or SITUATION_CHANNEL.get(item.get("situation"), "요청")


def _cell(text: str) -> str:
    return str(text).replace("|", "/").replace("\n", " ").strip()


def markdown_table(items: list[dict]) -> str:
    """사람이 읽는 시나리오 표(ID · 역할과 채널 · 입력 · 기대 경로 · 승인과 결과 · 확인 방법)."""
    rows = ["| ID | 역할 · 채널 | 입력 | 기대 경로 | 승인 · 결과 | 확인 방법 |", "|---|---|---|---|---|---|"]
    for it in items:
        exp = it.get("expect") or {}
        said = " → ".join(it.get("turns") or [])
        if it.get("images"):
            said += " + 캡처 " + ", ".join(Path(i["file"]).name for i in it["images"])
        if it.get("audio"):
            said += f" + 녹음 {it['audio'].get('name', '')}"
        route = f"{exp.get('intent')} → {exp.get('node')}" if exp.get("intent") else "(흐름 없음)"
        done = ["승인 카드" if exp.get("approval") else "승인 카드 없음"] + ([exp["result"]] if exp.get("result") else [])
        who = f"{it['account'].get('name', it['account']['id'])} · {channel_of(it)}"
        rows.append(f"| {it['id']} | {_cell(who)} | {_cell(said)} | `{route}` | {' · '.join(done)} | "
                    f"{_cell(it.get('human_check', ''))} |")
    return "\n".join(rows) + "\n"


def write_doc(items: list[dict], doc: Path = DOC) -> None:
    text = doc.read_text(encoding="utf-8")
    start, end = text.index(TABLE_START) + len(TABLE_START), text.index(TABLE_END)
    doc.write_text(text[:start] + "\n" + markdown_table(items) + text[end:], encoding="utf-8", newline="\n")
REQUIRED = ["id", "title", "account", "situation", "turns", "expect"]


def model_off(item: dict) -> bool:
    """model: off — YAML 은 따옴표 없는 off 를 거짓(False)으로 읽어서 둘 다 받는다."""
    return item.get("model") in ("off", False)


def _check(item: dict, where: str) -> list[str]:
    sid = str(item.get("id") or where)
    out = [f"{sid}: «{k}» 칸이 없다" for k in REQUIRED if k not in item]
    acc, exp = item.get("account") or {}, item.get("expect") or {}
    if item.get("situation") and item["situation"] not in SITUATIONS:
        out.append(f"{sid}: 모르는 상황 «{item['situation']}»")
    if acc and acc.get("role") not in ROLES:
        out.append(f"{sid}: 직무는 dev · non_dev 중 하나(지금 «{acc.get('role')}»)")
    if acc and not acc.get("id"):
        out.append(f"{sid}: account.id 가 없다")
    turns = item.get("turns")
    if "turns" in item and (not isinstance(turns, list) or not turns or not all(isinstance(t, str) and t.strip() for t in turns)):
        out.append(f"{sid}: «turns»는 말이 하나 이상 든 목록이어야 한다")
    intent, result = exp.get("intent"), exp.get("result")
    if result is not None and result not in RESULTS:
        out.append(f"{sid}: 모르는 기대 result «{result}»({' · '.join(sorted(RESULTS))})")
    if exp and intent is None:
        if result not in ("error", "silent") or exp.get("node") is not None:
            out.append(f"{sid}: 의도가 없으면(null) node 도 null 이고 result 는 error · silent 여야 한다")
    elif exp and intent not in INTENT_NODE:
        out.append(f"{sid}: 모르는 의도 «{intent}»")
    elif exp and exp.get("node") != INTENT_NODE[intent]:
        out.append(f"{sid}: 의도 «{intent}»의 노드는 «{INTENT_NODE[intent]}»(지금 «{exp.get('node')}»)")
    for k in ("must", "forbid", "tags"):
        if k in item and not isinstance(item[k], list):
            out.append(f"{sid}: «{k}»는 목록이어야 한다")
    if "channel" in item and item["channel"] not in CHANNELS:
        out.append(f"{sid}: 모르는 channel «{item['channel']}»({' · '.join(sorted(CHANNELS))})")
    if "model" in item and not model_off(item):
        out.append(f"{sid}: model 은 off 만 쓴다")
    if "tracker" in item and item["tracker"] != "demo":
        issues = item["tracker"].get("issues") if isinstance(item["tracker"], dict) else None
        if not isinstance(issues, list) or not all(isinstance(i, dict) and isinstance(i.get("number"), int)
                                                   and str(i.get("title") or "").strip() for i in issues):
            out.append(f"{sid}: «tracker»는 demo 또는 {{issues: [{{number, title}} …]}} 모양이어야 한다")
    for img in item.get("images") or []:
        if not isinstance(img, dict) or not isinstance(img.get("text"), str) or not (ROOT / str(img.get("file"))).is_file():
            out.append(f"{sid}: «images»는 [{{file: 저장소 안 파일, text: 글자}}] 모양이어야 한다({img})")
    if "audio" in item:
        audio = item["audio"]
        if (not isinstance(audio, dict) or not str(audio.get("name") or "").strip()
                or not isinstance(audio.get("transcript"), list) or not audio["transcript"]
                or not all(isinstance(t, str) for t in audio["transcript"])):
            out.append(f"{sid}: «audio»는 {{name: 녹음 이름, transcript: [조각마다 받아쓴 글 …]}} 모양이어야 한다")
    return out


def load(path: Path | str = DEFAULT_DIR) -> tuple[list[dict], list[str]]:
    """폴더(또는 파일)의 시나리오를 읽는다. 반환: (시나리오 목록, 문제 목록)."""
    path = Path(path)
    files = sorted(path.glob("*.yaml")) if path.is_dir() else [path]
    items, problems, seen = [], [], {}
    for f in files:
        try:
            data = yaml.safe_load(f.read_text(encoding="utf-8")) or []
        except yaml.YAMLError as e:
            problems.append(f"{f.name}: YAML 오류 {e}")
            continue
        if not isinstance(data, list):
            problems.append(f"{f.name}: 시나리오 목록(- id: …)이어야 한다")
            continue
        for i, item in enumerate(data):
            if not isinstance(item, dict):
                problems.append(f"{f.name}: {i}번째 항목이 시나리오가 아니다")
                continue
            problems += _check(item, f"{f.name}#{i}")
            sid = item.get("id")
            if sid in seen:
                problems.append(f"{sid}: id 중복({seen[sid]} · {f.name})")
            seen[sid] = f.name
            items.append({**item, "_file": f.name})
    return items, problems


def coverage(items: list[dict]) -> dict[str, list[str]]:
    """아직 시나리오가 없는 노드 · 상황."""
    nodes = {(it.get("expect") or {}).get("node") for it in items}
    sits = {it.get("situation") for it in items}
    return {"nodes": [n for n in NODES if n not in nodes], "situations": [s for s in SITUATIONS if s not in sits]}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    args = [a for a in sys.argv[1:] if a != "--write-doc"]
    items, problems = load(args[0] if args else DEFAULT_DIR)
    if "--write-doc" in sys.argv and not problems:
        write_doc(items)
        print(f"표를 다시 만들었다: {DOC}")
    for p in problems:
        print("문제:", p)
    miss = coverage(items)
    print(f"시나리오 {len(items)}개 · 문제 {len(problems)}개 · 빠진 노드 {miss['nodes']} · 빠진 상황 {miss['situations']}")
    sys.exit(1 if problems else 0)
