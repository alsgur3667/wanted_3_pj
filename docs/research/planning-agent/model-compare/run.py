"""서버 모델로 planning-doc 규칙에 맞춘 기획서를 절 단위로 쓰게 한다(로컬 전용 시험).

    python run.py <라벨>        예: python run.py qwen3-vl-8b
결과: <라벨>/<아이디어>.md, <라벨>/log.json. 모델은 터널 http://127.0.0.1:8210/v1 에 떠 있는 것을 쓴다.
작은 모델은 긴 글에 약해서, 틀(되묻기 · 가정 · 키워드) → 절 7개 → 역할별 검토를 따로 부른다.
"""
import json, re, sys, time, urllib.request
from pathlib import Path

HERE = Path(__file__).parent
API = "http://127.0.0.1:8210/v1"
IDEAS = [("meeting-room", "사내 회의실을 슬랙에서 말로 예약하는 봇"),
         ("pt-gym", "동네 헬스장 PT 예약과 운동 기록을 한 앱에서")]
TODAY = "2026-10-22"

RULES = """규칙(반드시 지킨다):
- 한국어 문어체(~다)로 쓴다. 각 절의 첫 문장은 그 절의 결론이며 **굵게** 쓴다(두괄식).
- 핵심 기능 키워드와 문제 키워드는 아래 «틀»에 있는 낱말을 그대로 되풀이한다.
- 사용자가 말하지 않은 목표 · 규칙 숫자(퍼센트, 분, 명, 원, 횟수 등)를 만들지 않는다. 필요하면 «목표값 미정»이라고 쓴다.
- 내 지식으로 아는 외부 사실(API 제한 등)은 끝에 «(확인 필요)»를 붙인다. 출처 없는 통계를 쓰지 않는다.
- 가정은 새로 만들지 않는다. «틀»의 가정 번호(A1 …)만 인용한다.
- 표 칸 · 제목은 짧게, 본문 문장은 «~의» 사슬 · 비유 없이 쓴다."""

MERMAID = """도면(mermaid) 규칙: ```mermaid 블록 하나. flowchart는 라벨을 큰따옴표로 감싸고 줄바꿈은 <br/>, 노드 15개 이하.
sequenceDiagram · gantt 라벨에는 따옴표를 쓰지 않는다. 날짜를 모르는 gantt는 `dateFormat X`, `axisFormat %s`, 칸마다 `작업 :a1, 0, 1` 처럼 시작 · 끝 숫자."""

SECTIONS = [
    ("1. 한 장 요약", "표(항목 | 내용): 이름 · 해결할 문제(키워드) · 대상 · 핵심 기능(키워드) · 다른 점 · 형태 · 기간. 그 아래 도면: 문제 → 해결 흐름(flowchart LR).", True),
    ("2. 핵심 기능", "키워드마다 «입력 → 결과» · 무엇이 달라지나 · 이번 범위 표. 도면: 기능 흐름(flowchart LR). 그 아래 «### 사용자 스토리» 표 3 ~ 5개: «<누구>로서 <무엇>을 하고 싶다. 그래야 <왜>» | 확인 기준.", True),
    ("3. 배경", "문제의 근거(출처가 없으면 «근거 없음»과 모을 근거 목록) · 지금 쓰는 방법 · 다른 서비스와 다른 점(확인 안 된 것은 «(확인 필요)»).", False),
    ("4. 사용 장면", "대표 장면 3 ~ 5개 표(언제 | 무슨 일 | 키워드). 도면: sequenceDiagram.", True),
    ("5. 정보 구조(IA)", "화면 · 메뉴 트리. 도면: flowchart LR, classDef로 «이번 범위»와 «다음»을 색으로 나눈다.", True),
    ("6. 개발 계획", "구조(도면 flowchart LR) · 우선순위(번호 목록) · 이번에 안 할 것 · 일정(날짜를 모르면 날짜 없는 gantt + «날짜는 정할 것») · «### 위험과 대응» 표.", True),
    ("7. 정할 것", "표(D1, D2 … | 무엇을 | 어디서 정하나). 목표값 · 기간처럼 정해지지 않은 것을 모두 모은다.", False),
]


def chat(messages, max_tokens=1500, as_json=False):
    model = json.loads(urllib.request.urlopen(API + "/models", timeout=30).read())["data"][0]["id"]
    body = {"model": model, "messages": messages, "temperature": 0.3, "max_tokens": max_tokens,
            "chat_template_kwargs": {"enable_thinking": False}}
    t = time.perf_counter()
    req = urllib.request.Request(API + "/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
    j = json.loads(urllib.request.urlopen(req, timeout=600).read())
    text = j["choices"][0]["message"]["content"] or ""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    if as_json:
        text = json.loads(text[text.find("{"):text.rfind("}") + 1])
    return text, time.perf_counter() - t, j["usage"]["completion_tokens"], model


FRAME = """아이디어: «{idea}»
사용자에게 물을 수 없으므로 되묻기 질문과 가정을 함께 만든다. 설명 없이 JSON 하나만 출력한다. 형식:
{{"questions": [{{"q": "질문", "options": ["권장안", "다른 안"], "recommended": "권장안"}}],
 "assumptions": ["A1 내용", "A2 내용"],
 "name": "서비스 이름(가칭)", "one_liner": "<누구의> <무슨 문제를> 줄이려고 <무엇을> 만든다",
 "users": "대상", "problems": ["문제 키워드", "…"], "features": ["기능 키워드", "…"], "difference": "다른 점 한 줄"}}
questions 는 5개(누가 쓰나 → 지금 무엇이 불편한가 → 꼭 되어야 하는 것 하나 → 이번에 안 할 것 → 제약), problems 는 3개 이내, features 는 2 ~ 3개."""


def write(idea_slug, idea, label):
    log = {"idea": idea, "calls": []}
    frame, sec, tok, model = chat([{"role": "user", "content": FRAME.format(idea=idea)}], 1500, as_json=True)
    log["model"] = model; log["calls"].append({"step": "틀", "sec": round(sec, 1), "tokens": tok})
    frame_txt = json.dumps({k: frame[k] for k in ("name", "one_liner", "users", "problems", "features", "difference", "assumptions")}, ensure_ascii=False)
    parts = []
    for title, spec, need_diagram in SECTIONS:
        prompt = (f"아이디어: «{idea}»\n틀: {frame_txt}\n이미 쓴 절 제목: {[p[0] for p in parts]}\n\n"
                  f"«## {title}» 절의 본문만 Markdown으로 쓴다(절 제목 줄은 쓰지 않는다).\n내용: {spec}\n{RULES}\n"
                  + (MERMAID if need_diagram else "도면은 넣지 않는다."))
        body, sec, tok, _ = chat([{"role": "user", "content": prompt}], 1800)
        body = re.sub(r"^##\s*" + re.escape(title) + r".*\n", "", body.strip())
        parts.append((title, body)); log["calls"].append({"step": title, "sec": round(sec, 1), "tokens": tok})
    # 역할별 검토: 절 첫 문장들만 보고 질문을 만든다(문서 전체는 문맥에 다 안 들어갈 수 있음)
    heads = "\n".join(f"{t}: {b.strip().splitlines()[0][:200]}" for t, b in parts if b.strip())
    review, sec, tok, _ = chat([{"role": "user", "content":
        f"아래는 기획서 «{frame['name']}»의 절별 첫 문장이다.\n{heads}\n\n실제 사용자 · 만드는 사람(개발) · 반대하는 사람 세 역할로 읽고, "
        "역할마다 질문 1 ~ 2개를 낸다. Markdown 표 하나만 출력한다: | 역할 | 나온 질문 | 반영할 곳(절 번호 또는 «7. 정할 것») |. 답을 지어내지 않는다."}], 800)
    log["calls"].append({"step": "역할별 검토", "sec": round(sec, 1), "tokens": tok})
    for i, (t, b) in enumerate(parts):
        if t.startswith("6."):
            parts[i] = (t, b + "\n\n### 역할별 검토에서 나온 것\n\n" + review.strip())
    a_rows = "\n".join(f"| {a.split(' ', 1)[0] if re.match(r'A\d', a) else f'A{k + 1}'} | {a.split(' ', 1)[1] if re.match(r'A\d', a) else a} |"
                       for k, a in enumerate(frame["assumptions"]))
    doc = (f"# {frame['name']} 기획서\n\n기준일: {TODAY} · 상태: **초안** · 근거 문서: 없음 · 작성: 서버 모델 {model}\n\n"
           f"> {frame['one_liner']}\n\n| 가정 | 내용 |\n|---|---|\n{a_rows}\n\n"
           + "\n\n".join(f"## {t}\n\n{b.strip()}" for t, b in parts) + "\n")
    out = HERE / label / f"{idea_slug}.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text(doc, encoding="utf-8", newline="\n")
    log["questions"] = frame["questions"]
    log["total_sec"] = round(sum(c["sec"] for c in log["calls"]), 1)
    log["total_tokens"] = sum(c["tokens"] for c in log["calls"])
    return log


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    label = sys.argv[1]
    logs = {}
    for slug, idea in IDEAS:
        try:
            logs[slug] = write(slug, idea, label)
            print(f"{slug}: {logs[slug]['total_sec']}초 · {logs[slug]['total_tokens']}토큰 · 호출 {len(logs[slug]['calls'])}번")
        except Exception as e:
            logs[slug] = {"error": repr(e)}; print(f"{slug}: 실패 {e!r}")
    (HERE / label / "log.json").write_text(json.dumps(logs, ensure_ascii=False, indent=1), encoding="utf-8")
