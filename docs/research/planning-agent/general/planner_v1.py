"""범용 기획서 파이프라인(로컬 전용 시험). 자료가 있든 아이디어 한 줄만 있든 같은 방식으로 쓴다.

    python planner.py <사례 이름>          cases.json 의 사례 하나
    python planner.py all                  모든 사례

원칙: 사실은 자료에서 원문 인용으로 확인된 것만 쓴다(코드가 대조). 모델이 하는 추론은 «기획 판단»뿐이고,
판단마다 기대는 사실 카드 번호를 붙인다. 근거가 없는 것은 가정이나 «사용자가 정할 것»으로 보낸다.

단계
  A. 사실 뽑기(모델)   파일마다 사실 카드: 종류 · 내용 · 원문 인용
  B. 사실 확인(코드)   인용이 원문에 있는가, 카드 내용의 숫자가 인용에 있는가 → 아니면 버림
  C. 기획 판단(모델)   확인된 카드만 보고 이름 · 한 줄 · 문제 · 키워드 · 장면 · 스토리 · 판단 · 위험 · 가정 · 정할 것을 JSON으로
  D. 검사 · 보정       C의 숫자가 카드에 있는가, 카드 번호가 실제인가, 결론 길이 · 중복 → 틀린 칸만 다시
  E. 문서 만들기(코드) 표 · 도면 · 인용 번호를 코드가 채운다
  F. 문서 검사(코드)   구조 · 도면 · 숫자 · 인용 · 다른 문자
"""
import json, re, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

HERE = Path(__file__).parent
# 시험 자료가 있는 상위 폴더(세 프로젝트 저장소를 담은 폴더). 기본은 이 저장소의 세 단계 위. PLANNING_ROOT로 바꾼다
ROOT = Path(__import__("os").environ.get("PLANNING_ROOT", Path(__file__).resolve().parents[7]))
API = "http://127.0.0.1:8210/v1"
CHECK = Path.home() / ".claude/skills/planning-doc/check_mermaid.py"
HAN = re.compile(r"[\u4e00-\u9fff\u3001\u3002]")
NUM = re.compile(r"\d+(?:[.,]\d+)?")
STATS = {"calls": 0, "sec": 0.0, "tokens": 0}
TODAY = "2026-10-22"

CARD_TYPES = ["목표", "사용자", "문제", "기능", "정의", "수치", "날짜", "범위-한다", "범위-안한다", "결정", "미정", "화면", "위험", "제약"]


# ---------- 모델 호출 ----------

def chat(system, user, max_tokens=4000):
    model = json.loads(urllib.request.urlopen(API + "/models", timeout=30).read())["data"][0]["id"]
    body = {"model": model, "temperature": 0.7, "top_p": 0.8, "top_k": 20, "min_p": 0, "max_tokens": max_tokens,
            "messages": ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": user}],
            "chat_template_kwargs": {"enable_thinking": False}}
    t = time.perf_counter()
    req = urllib.request.Request(API + "/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
    j = json.loads(urllib.request.urlopen(req, timeout=1800).read())
    STATS["calls"] += 1; STATS["sec"] += time.perf_counter() - t; STATS["tokens"] += j["usage"]["completion_tokens"]
    return re.sub(r"<think>.*?</think>", "", j["choices"][0]["message"].get("content") or "", flags=re.S).strip()


def chat_json(system, user, max_tokens=4000, tries=2):
    for _ in range(tries):
        out = chat(system, user + "\n\n설명 없이 JSON 하나만 출력한다.", max_tokens)
        s, e = out.find("{"), out.rfind("}")
        try:
            return json.loads(out[s:e + 1])
        except ValueError:
            continue
    raise RuntimeError("JSON 을 받지 못했다")


# ---------- A · B. 사실 카드 ----------

def norm(s):
    """대조용: 표시 · 공백 · 따옴표를 걷어낸다."""
    return re.sub(r"[\s*`«»\"'“”‘’|#>_\-–—·.,:;()\[\]{}]", "", s)


EXTRACT = """너는 자료에서 사실만 뽑는 사람이다. 판단 · 제안 · 요약 평가를 하지 않는다.
아래 자료에서 기획서에 쓸 사실을 카드로 뽑는다. 카드마다:
- type: {types} 중 하나
- text: 사실을 한 문장으로(자료의 뜻을 바꾸지 않는다. 숫자 · 날짜 · 이름은 자료 그대로)
- quote: text의 근거가 되는 자료 원문 구절을 **글자 그대로** 복사(10 ~ 80자). 고쳐 쓰지 않는다
자료에 없는 것은 카드로 만들지 않는다. 15 ~ 40장. 형식: {{"cards": [{{"type": "", "text": "", "quote": ""}}]}}"""


def extract_cards(files):
    cards, rejected = [], []
    for f in files:
        src = Path(f).read_text(encoding="utf-8")
        name = Path(f).name
        try:
            got = chat_json(EXTRACT.format(types=", ".join(CARD_TYPES)), f"# 자료: {name}\n\n{src}", 6000).get("cards", [])
        except RuntimeError:
            got = []
        ns = norm(src)
        for c in got:
            q, t = str(c.get("quote", "")), str(c.get("text", ""))
            why = None
            if len(norm(q)) < 6 or norm(q) not in ns:
                why = "인용이 원문에 없다"
            elif any(norm(n) not in norm(q) for n in NUM.findall(t)):
                why = "내용의 숫자가 인용에 없다"
            elif HAN.search(t):
                why = "한자가 섞였다"
            item = {"type": c.get("type", ""), "text": t, "quote": q, "source": name}
            (rejected if why else cards).append({**item, "why": why} if why else item)
    for i, c in enumerate(cards, 1):
        c["id"] = f"F{i}"
    return cards, rejected


# ---------- C · D. 기획 판단 ----------

PLAN = """너는 기획자다. 사실을 바꾸지 않고, 기획에 대한 판단만 한다.
입력: (1) 사실 카드 목록(자료에서 원문으로 확인된 것. 카드 번호 F1, F2 …) (2) 사용자가 준 아이디어(있으면)
할 일: 이 서비스의 기획서에 들어갈 내용을 JSON으로 낸다.

규칙
- 사실(숫자 · 날짜 · 이름 · 정해진 결정)은 카드에 있는 것만 쓰고, 쓴 곳에 카드 번호를 basis 로 단다.
- 카드에 없는 것을 사실처럼 쓰지 않는다. 기획자로서 판단한 것(우선순위, 사용 흐름, 위험, 화면 제안)은 proposals · scenes · risks 에 쓰되 basis 에 기대는 카드 번호를 단다. 기댈 카드가 없으면 basis 를 ["아이디어"] 로 두고 «제안»임이 드러나게 쓴다.
- 서비스를 만들려면 꼭 정해야 하는데 자료에 없는 것은 open_questions 로 보낸다(사용자가 채울 칸). 질문마다 왜 필요한지, 고를 수 있는 안 2 ~ 3개, 권장안을 단다.
- 가정(assumptions)은 «정하지 않으면 기획서를 쓸 수 없어서 임시로 둔 것»만. 가정마다 나중에 확인할 질문 번호(open_questions 의 순서, Q1 …)를 단다.
- 숫자는 카드에 있는 숫자만 쓴다. 목표 · 규칙 숫자를 만들지 않는다.
- 한국어만, 문어체(~다). 한자 · 중국어 문장부호 금지.
- leads: 기획서 절 1 ~ 7의 결론 한 문장씩(각 100자 안쪽, 서로 다르게). 절: 1 한 장 요약, 2 핵심 기능, 3 배경, 4 사용 장면, 5 화면 구성, 6 개발 계획, 7 정할 것.

형식:
{"name": "", "one_liner": "<누구의> <무슨 문제를> 줄이려고 <무엇을> 만든다", "one_liner_basis": [],
 "users": [{"who": "", "basis": []}],
 "problems": [{"keyword": "짧은 낱말", "detail": "", "basis": []}],
 "features": [{"keyword": "짧은 낱말", "input": "", "output": "", "change": "무엇이 달라지나", "scope": "이번 범위 / 나중 / 정할 것", "basis": []}],
 "difference": {"text": "", "basis": []},
 "scenes": [{"who": "", "action": "", "service": "서비스가 하는 일", "feature": "기능 keyword", "basis": []}],
 "stories": [{"feature": "", "story": "<누구>로서 <무엇>을 하고 싶다. 그래야 <왜>", "check": "확인 기준", "basis": []}],
 "screens": [{"name": "", "parts": ["", ""], "status": "자료에 있음 / 제안", "basis": []}],
 "proposals": [{"text": "기획 판단", "basis": []}],
 "priorities": [{"order": 1, "what": "", "why": "", "basis": []}],
 "out_of_scope": [{"text": "", "basis": []}],
 "schedule": [{"what": "", "start": "YYYY-MM-DD 또는 빈칸", "end": "YYYY-MM-DD 또는 빈칸", "basis": []}],
 "risks": [{"risk": "", "response": "", "basis": []}],
 "assumptions": [{"text": "", "check_q": "Q1"}],
 "open_questions": [{"q": "", "why": "", "options": ["", ""], "recommended": "", "basis": []}],
 "leads": {"1": "", "2": "", "3": "", "4": "", "5": "", "6": "", "7": ""}}"""


def all_texts(x):
    if isinstance(x, dict):
        for k, v in x.items():
            if k != "basis":
                yield from all_texts(v)
    elif isinstance(x, list):
        for v in x:
            yield from all_texts(v)
    elif isinstance(x, str):
        yield x


def plan_issues(plan, cards, idea):
    """기획 판단 JSON에서 고칠 곳(칸 이름, 이유)."""
    ids = {c["id"] for c in cards}
    pool = norm(" ".join(c["text"] + " " + c["quote"] for c in cards) + " " + (idea or ""))
    out = []
    for key, val in plan.items():
        if key == "leads":
            continue
        for t in all_texts(val):
            bad = [n for n in NUM.findall(t) if norm(n) not in pool and not re.fullmatch(r"[1-9]", n)]
            if bad and not re.search(r"Q\d|F\d|A\d|D\d", t):
                out.append((key, f"카드에 없는 숫자 {bad}: «{t[:50]}»"))
            if HAN.search(t):
                out.append((key, f"한자 · 중국어 문장부호: «{t[:40]}»"))
        for item in (val if isinstance(val, list) else [val] if isinstance(val, dict) else []):
            if isinstance(item, dict):
                for b in item.get("basis", []) or []:
                    if b != "아이디어" and b not in ids:
                        out.append((key, f"없는 카드 번호 {b}"))
    leads = plan.get("leads", {})
    vals = [v for v in leads.values() if v]
    if len(vals) != 7 or len(set(vals)) != len(vals) or any(len(v) > 100 for v in vals):
        out.append(("leads", "절 결론 7개가 모두 있고, 서로 다르고, 각 100자 안쪽이어야 한다"))
    if not plan.get("open_questions"):
        out.append(("open_questions", "사용자가 정할 것이 비었다. 자료에 없어서 정해야 하는 것을 모은다"))
    if "문제" not in plan.get("one_liner", "") and not re.search(r"줄이|해결|덜", plan.get("one_liner", "")):
        out.append(("one_liner", "한 줄 소개에 해결할 문제가 드러나지 않는다"))
    seen, uniq = set(), []
    for k, w in out:
        if (k, w) not in seen:
            seen.add((k, w)); uniq.append((k, w))
    return uniq


def make_plan(cards, idea):
    card_txt = "\n".join(f"{c['id']} [{c['type']}] {c['text']}" for c in cards) or "(카드 없음 — 자료가 없다. 아이디어만으로 판단하고, 정할 것을 넉넉히 모은다)"
    user = f"# 사실 카드\n{card_txt}\n\n# 아이디어\n{idea or '(없음)'}"
    plan = chat_json(PLAN, user, 7000)
    log = {"issues_before": [], "fixed": 0}
    for _ in range(2):                                  # 틀린 칸만 다시 받는다(최대 2바퀴)
        issues = plan_issues(plan, cards, idea)
        if not issues:
            break
        log["issues_before"].append([w[:60] for _, w in issues])
        for key in dict.fromkeys(k for k, _ in issues):
            whys = "; ".join(w for k, w in issues if k == key)
            try:
                patch = chat_json(PLAN, user + f"\n\n# 이미 쓴 기획(JSON)\n{json.dumps(plan, ensure_ascii=False)[:9000]}\n\n"
                                  f"«{key}» 칸에 문제가 있다: {whys}\n«{key}» 칸만 고쳐서 {{\"{key}\": …}} 형식으로 낸다.", 3000)
            except RuntimeError:
                continue
            if key in patch and type(patch[key]) is type(plan.get(key, patch[key])):
                plan[key] = patch[key]; log["fixed"] += 1
    log["issues_after"] = [w[:60] for _, w in plan_issues(plan, cards, idea)]
    return plan, log


# ---------- E. 문서 만들기(코드) ----------

def cite(b):
    b = [x for x in (b or []) if x]
    if not b:
        return ""
    return " [" + ", ".join("제안" if x == "아이디어" else x for x in b) + "]"


def esc(s):
    return str(s).replace("|", "/").replace("\n", " ").strip()


def label(s):
    return re.sub(r'["\[\]()]', "", str(s))[:40]


def render(plan, cards, idea, sources):
    L = plan.get("leads", {})
    lead = lambda n: f"**{L.get(str(n), '').strip().strip('*')}**\n" if L.get(str(n)) else ""
    qs = plan.get("open_questions", [])
    out = [f"# {plan.get('name', '기획서')} 기획서", "",
           f"기준일: {TODAY} · 상태: 초안 · 근거: {', '.join(sources) if sources else '아이디어 한 줄(자료 없음)'}", "",
           f"> {plan.get('one_liner', '')}{cite(plan.get('one_liner_basis'))}", "",
           "읽는 법: [F번호]는 자료에서 원문으로 확인한 사실(맨 끝 «사실 카드»), [제안]은 기획 판단, [A번호]는 가정, [D번호]는 사용자가 정할 것이다.", ""]
    if plan.get("assumptions"):
        out += ["| 가정 | 내용 | 확인할 것 |", "|---|---|---|"]
        for i, a in enumerate(plan["assumptions"], 1):
            q = re.sub(r"Q(\d+)", r"D\1", str(a.get("check_q", "")))
            out.append(f"| A{i} | {esc(a.get('text', ''))} | {q} |")
        out.append("")
    # 1
    probs, feats = plan.get("problems", []), plan.get("features", [])
    sched = [s for s in plan.get("schedule", []) if s.get("start")]
    period = f"{min(s['start'] for s in sched)} ~ {max((s.get('end') or s['start']) for s in sched)}" if sched else "정할 것"
    out += ["## 1. 한 장 요약", "", lead(1), "| 항목 | 내용 |", "|---|---|",
            f"| 이름 | {esc(plan.get('name', ''))} |",
            f"| 해결할 문제 | {' · '.join(esc(p.get('keyword', '')) for p in probs)} |",
            f"| 대상 | {' · '.join(esc(u.get('who', '')) for u in plan.get('users', []))} |",
            f"| 핵심 기능 | {' · '.join(esc(f.get('keyword', '')) for f in feats)} |",
            f"| 다른 점 | {esc(plan.get('difference', {}).get('text', ''))}{cite(plan.get('difference', {}).get('basis'))} |",
            f"| 기간 | {period} |", "", "```mermaid", "flowchart LR", '    subgraph P["지금의 문제"]']
    for i, p in enumerate(probs, 1):
        out.append(f'        P{i}["{label(p.get("keyword", ""))}"]')
    out += ["    end", f'    M["{label(plan.get("name", "서비스"))}"]']
    for i, f in enumerate(feats, 1):
        out.append(f'    M --> R{i}["{label(f.get("keyword", ""))}"]')
    out += [f"    P{i} --> M" for i in range(1, len(probs) + 1)] + ["```", ""]
    # 2
    out += ["## 2. 핵심 기능", "", lead(2), "| 키워드 | 입력 → 결과 | 무엇이 달라지나 | 이번 범위 | 근거 |", "|---|---|---|---|---|"]
    for f in feats:
        out.append(f"| **{esc(f.get('keyword', ''))}** | {esc(f.get('input', ''))} → {esc(f.get('output', ''))} | {esc(f.get('change', ''))} | "
                   f"{esc(f.get('scope', ''))} | {cite(f.get('basis')).strip(' []') or '제안'} |")
    out += ["", "```mermaid", "flowchart LR"]
    for i, f in enumerate(feats, 1):
        out += [f'    I{i}["{label(f.get("input", ""))}"] --> K{i}["{label(f.get("keyword", ""))}"]',
                f'    K{i} --> O{i}["{label(f.get("output", ""))}"]']
    out += ["```", "", "### 사용자 스토리", "", "| 기능 | 스토리 | 확인 기준 |", "|---|---|---|"]
    for s in plan.get("stories", []):
        out.append(f"| {esc(s.get('feature', ''))} | {esc(s.get('story', ''))}{cite(s.get('basis'))} | {esc(s.get('check', ''))} |")
    # 3
    facts = [c for c in cards if c["type"] in ("문제", "수치", "목표", "사용자", "제약")]
    out += ["", "## 3. 배경", "", lead(3), "**자료에서 확인한 사실**", ""]
    out += [f"- {c['text']} [{c['id']}]" for c in facts[:10]] or ["- 자료가 없어 확인한 사실이 없다. 근거로 모을 것은 7절에 있다."]
    for p in probs:
        if p.get("detail"):
            out.append(f"- {p['keyword']}: {p['detail']}{cite(p.get('basis'))}")
    out += ["", "**기획 판단**", ""] + [f"- {p.get('text', '')}{cite(p.get('basis'))}" for p in plan.get("proposals", [])]
    # 4
    out += ["", "## 4. 사용 장면", "", lead(4), "| 누가 | 하는 일 | 서비스가 하는 일 | 기능 |", "|---|---|---|---|"]
    for s in plan.get("scenes", []):
        out.append(f"| {esc(s.get('who', ''))} | {esc(s.get('action', ''))} | {esc(s.get('service', ''))}{cite(s.get('basis'))} | {esc(s.get('feature', ''))} |")
    whos = list(dict.fromkeys(label(s.get("who", "사용자")) for s in plan.get("scenes", [])))
    out += ["", "```mermaid", "sequenceDiagram"] + [f"    actor U{i} as {w}" for i, w in enumerate(whos, 1)] + ["    participant S as 서비스"]
    for s in plan.get("scenes", []):
        u = f"U{whos.index(label(s.get('who', '사용자'))) + 1}"
        out += [f"    {u}->>S: {label(s.get('action', ''))}", f"    S-->>{u}: {label(s.get('service', ''))}"]
    out += ["```", ""]
    # 5
    scr = plan.get("screens", [])
    out += ["## 5. 화면 구성", "", lead(5)]
    if scr:
        out += ["| 화면 | 들어가는 것 | 상태 |", "|---|---|---|"]
        out += [f"| {esc(s.get('name', ''))} | {esc(' · '.join(s.get('parts', [])))} | {esc(s.get('status', ''))}{cite(s.get('basis'))} |" for s in scr]
        out += ["", "```mermaid", "flowchart LR", f'    APP["{label(plan.get("name", "서비스"))}"]']
        for i, s in enumerate(scr, 1):
            out.append(f'    APP --> S{i}["{label(s.get("name", ""))}"]')
            for j, p in enumerate(s.get("parts", [])[:4], 1):
                out.append(f'    S{i} --> S{i}P{j}["{label(p)}"]')
        out += ["    classDef given fill:#dcfce7,stroke:#15803d", "    classDef proposed fill:#fef3c7,stroke:#b45309,stroke-dasharray:5 3"]
        out += [f"    class S{i} {'given' if '자료' in s.get('status', '') else 'proposed'}" for i, s in enumerate(scr, 1)]
        out += ["```", "", "초록은 자료에 있는 화면, 노랑 점선은 기획 제안이다."]
    else:
        out.append("자료에 화면 정보가 없다. 화면 구성은 7절에서 정한다.")
    # 6
    out += ["", "## 6. 개발 계획", "", lead(6), "| 순서 | 무엇 | 왜 |", "|---|---|---|"]
    out += [f"| {p.get('order', '')} | {esc(p.get('what', ''))} | {esc(p.get('why', ''))}{cite(p.get('basis'))} |" for p in plan.get("priorities", [])]
    out += ["", "**이번에 하지 않는 것**", ""] + [f"- {o.get('text', '')}{cite(o.get('basis'))}" for o in plan.get("out_of_scope", [])]
    if sched:
        out += ["", "```mermaid", "gantt", "    dateFormat YYYY-MM-DD", "    axisFormat %m/%d", "    section 일정"]
        for i, s in enumerate(sched, 1):
            out.append(f"    {label(s.get('what', '')).replace(':', ' ')} :s{i}, {s['start']}, {s.get('end') or s['start']}")
        out += ["```"]
    else:
        out += ["", "일정은 자료에 없다. 7절에서 정한다."]
    out += ["", "### 위험과 대응", "", "| 위험 | 대응 |", "|---|---|"]
    out += [f"| {esc(r.get('risk', ''))} | {esc(r.get('response', ''))}{cite(r.get('basis'))} |" for r in plan.get("risks", [])]
    # 7
    out += ["", "## 7. 정할 것 — 사용자가 채울 칸", "", lead(7), "| 번호 | 정할 것 | 왜 필요한가 | 고를 수 있는 안 | 권장 |", "|---|---|---|---|---|"]
    for i, q in enumerate(qs, 1):
        out.append(f"| D{i} | {esc(q.get('q', ''))} | {esc(q.get('why', ''))} | {esc(' / '.join(q.get('options', [])))} | {esc(q.get('recommended', ''))} |")
    if cards:
        out += ["", "## 사실 카드 (자료에서 원문 인용으로 확인)", "", "| 번호 | 종류 | 사실 | 원문 | 출처 |", "|---|---|---|---|---|"]
        out += [f"| {c['id']} | {c['type']} | {esc(c['text'])} | «{esc(c['quote'])}» | {c['source']} |" for c in cards]
    return "\n".join(x for x in out if x is not None) + "\n"


# ---------- F. 문서 검사(코드, 어느 자료에나 같음) ----------

def doc_check(doc, cards, idea):
    ids = {c["id"] for c in cards}
    pool = norm(" ".join(c["text"] + " " + c["quote"] for c in cards) + " " + (idea or "") + " " + TODAY)
    body = re.sub(r"```mermaid.*?```", "", doc, flags=re.S).split("## 사실 카드")[0]
    issues = []
    if re.findall(r"^## (\d)\.", body, flags=re.M) != [str(i) for i in range(1, 8)]:
        issues.append("1 ~ 7절이 순서대로 한 번씩 있지 않다")
    for ref in set(re.findall(r"\bF\d+\b", body)):
        if ref not in ids:
            issues.append(f"없는 카드 번호 {ref}")
    for line in body.splitlines():
        if line.startswith(("기준일", "#", "|---")) or re.match(r"\|\s*(A|D)\d+\s*\|", line):
            continue
        bad = [n for n in NUM.findall(re.sub(r"\b[FADQS]\d+\b|\d+\.\s|\d+절", "", line)) if norm(n) not in pool and not re.fullmatch(r"[1-9]", n)]
        if bad:
            issues.append(f"근거 없는 숫자 {bad}: {line.strip()[:50]}")
        if HAN.search(line):
            issues.append(f"한자: {line.strip()[:40]}")
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
        f.write(doc)
    out = subprocess.run(["uv", "run", "--no-project", "--with", "playwright", "python", str(CHECK), f.name], capture_output=True, text=True, encoding="utf-8").stdout
    m = re.search(r"(\d+)개 중 오류 (\d+)개", out)
    sentences = [l for l in body.splitlines() if l.strip() and not l.startswith(("#", "|---", "기준일", "읽는 법", "```"))]
    cited = [l for l in sentences if re.search(r"\[(F\d+|제안|A\d+|D\d+)", l) or l.startswith("| D") or l.startswith("| A")]
    return {"issues": issues, "diagrams": f"{int(m.group(1)) - int(m.group(2))}/{m.group(1)}" if m else "?",
            "cited_ratio": round(len(cited) / max(len(sentences), 1), 2), "chars": len(body)}


# ---------- 실행 ----------

def run(case):
    t0 = time.perf_counter(); s0 = dict(STATS)
    files = [str(ROOT / f) for f in case.get("files", [])]
    cards, rejected = extract_cards(files) if files else ([], [])
    plan, plog = make_plan(cards, case.get("idea"))
    doc = render(plan, cards, case.get("idea"), [Path(f).name for f in files])
    chk = doc_check(doc, cards, case.get("idea"))
    out_dir = HERE / "out"; out_dir.mkdir(exist_ok=True)
    (out_dir / f"{case['name']}.md").write_text(doc, encoding="utf-8", newline="\n")
    (out_dir / f"{case['name']}.plan.json").write_text(json.dumps({"cards": cards, "rejected": rejected, "plan": plan}, ensure_ascii=False, indent=1), encoding="utf-8")
    log = {"case": case["name"], "sec": round(time.perf_counter() - t0, 1), "calls": STATS["calls"] - s0["calls"],
           "cards": len(cards), "rejected": len(rejected), "plan_fix": plog, "open_questions": len(plan.get("open_questions", [])),
           "assumptions": len(plan.get("assumptions", [])), "proposals": len(plan.get("proposals", [])), **chk}
    print(json.dumps(log, ensure_ascii=False))
    return log


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    cases = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
    pick = sys.argv[1]
    logs = [run(c) for c in cases if pick in ("all", c["name"])]
    (HERE / "out" / f"log-{pick}.json").write_text(json.dumps(logs, ensure_ascii=False, indent=1), encoding="utf-8")
