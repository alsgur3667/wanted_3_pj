"""범용 기획서 파이프라인 v2(로컬 전용 시험). 자료가 있든 아이디어 한 줄만 있든 같은 방식으로 쓴다.

    python planner.py <사례 이름>          cases.json 의 사례 하나
    python planner.py all                  모든 사례
    python planner.py --render <사례>      모델 없이 out/<사례>.plan.json 으로 문서만 다시 만든다

원칙: 사실은 자료에서 원문 인용으로 확인된 것만 쓴다(코드가 대조). 모델이 하는 추론은 «기획 판단»뿐이고,
판단마다 기대는 사실 카드 번호를 붙인다. 근거가 없는 것은 가정이나 «사용자가 정할 것»으로 보낸다.

단계
  A. 사실 고르기(모델) 파일마다 사실이 담긴 번호와 종류
  B. 사실 확인(코드)   자료를 [번호] 문장 · 줄로 나누고 모델은 번호만 고른다(카드 = 원문 그대로). 일정 줄은 코드가 챙김. 중복 합침
  C. 기획 판단(모델)   확인된 카드만 보고 JSON. 기본 빈칸(대상 · 기간 · 인원 · 성공 기준 · 자료)이 카드에 없으면 질문으로
  D. 검사 · 보정       숫자 · 카드 번호 · 빈칸 질문(코드) → 틀린 칸만 다시. 남은 근거 없는 숫자 · 날짜는 코드가 지움
  D2. 대조(모델)       결정 · 범위 카드와 어긋나는 항목, 근거 번호가 내용을 받치지 않는 항목 → 그 칸만 다시
  D3. 다듬기(모델)     문장만 다듬는다. 숫자 · 카드 번호가 바뀌거나 길이가 크게 변하면 그 문장은 버린다
  E. 문서 만들기(코드) 표 · 도면 · 인용 번호를 코드가 채운다. 부록에는 본문이 인용한 카드만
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
FREF = re.compile(r"\bF\d+\b")
STATS = {"calls": 0, "sec": 0.0, "tokens": 0}
TODAY = "2026-10-22"

CARD_TYPES = ["목표", "사용자", "문제", "기능", "정의", "수치", "날짜", "범위-한다", "범위-안한다", "결정", "미정", "화면", "위험", "제약"]
RULE_TYPES = ("결정", "범위-한다", "범위-안한다", "제약", "정의", "목표")
# 기획서를 쓰려면 꼭 있어야 하는 빈칸. 카드에서 찾지 못하면 open_questions 에 그 칸의 질문이 있어야 한다
SLOTS = {
    "대상": lambda cs: any(c["type"] == "사용자" for c in cs),
    "기간": lambda cs: any(c["type"] == "날짜" or re.search(r"\d{4}-\d{2}-\d{2}|마감|\d+\s*주", c["quote"]) for c in cs),
    "인원": lambda cs: any(re.search(r"\d+\s*(명|인)|팀원|역할", c["context"]) for c in cs),
    "성공 기준": lambda cs: any(re.search(r"목표|성공|지표|평가|기준", c["context"]) for c in cs),
    "자료": lambda cs: any(re.search(r"데이터|자료|수집|원천", c["context"]) for c in cs),
}
LIMITS = {"problems": 3, "features": 4, "scenes": 4, "stories": 4, "proposals": 4, "priorities": 4, "risks": 4, "out_of_scope": 4, "screens": 4}


# ---------- 모델 호출 ----------

def chat(system, user, max_tokens=4000, temperature=0.7):
    model = json.loads(urllib.request.urlopen(API + "/models", timeout=30).read())["data"][0]["id"]
    body = {"model": model, "temperature": temperature, "top_p": 0.8, "top_k": 20, "min_p": 0, "max_tokens": max_tokens,
            "messages": ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": user}],
            "chat_template_kwargs": {"enable_thinking": False}}
    t = time.perf_counter()
    req = urllib.request.Request(API + "/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
    for attempt in range(4):                            # 터널이 끊기면 run_gpu0.sh 가 다시 잇는다. 그동안 기다렸다 다시 보낸다
        try:
            j = json.loads(urllib.request.urlopen(req, timeout=1800).read())
            break
        except (ConnectionError, urllib.error.URLError, OSError) as e:
            if attempt == 3:
                raise
            print(f"  (연결 끊김, 20초 뒤 다시: {type(e).__name__})", flush=True); time.sleep(20)
    STATS["calls"] += 1; STATS["sec"] += time.perf_counter() - t; STATS["tokens"] += j["usage"]["completion_tokens"]
    return re.sub(r"<think>.*?</think>", "", j["choices"][0]["message"].get("content") or "", flags=re.S).strip()


def chat_json(system, user, max_tokens=4000, tries=2, temperature=0.7):
    for _ in range(tries):
        out = chat(system, user + "\n\n설명 없이 JSON 하나만 출력한다.", max_tokens, temperature)
        s, e = out.find("{"), out.rfind("}")
        try:
            return json.loads(out[s:e + 1])
        except ValueError:
            continue
    raise RuntimeError("JSON 을 받지 못했다")


# ---------- A · B. 사실 카드 ----------

def norm(s):
    """대조용: 표시 · 공백 · 따옴표를 걷어낸다."""
    return re.sub(r"[\s*`«»\"'“”‘’|#>_\-–—·.,:;()\[\]{}/]", "", s)


def clean_line(s):
    s = re.sub(r"^\s*(?:[-*>]|\d+\.|#+)\s*", "", s)
    s = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"\*\*|`|<[^>]+>", "", s).replace("|", " / ")
    return re.sub(r"\s+", " ", s).strip(" /")


EXTRACT = """너는 자료에서 기획서에 쓸 사실을 고르는 사람이다. 판단 · 요약 · 바꿔 쓰기를 하지 않는다.
자료는 [번호] 붙은 문장 · 줄로 나뉘어 있다. 기획서에 쓸 사실이 담긴 번호를 고르고 종류를 단다.
- type: {types} 중 하나
- 꼭 고를 것: 서비스 정의 · 목표, 사용자, 문제, 핵심 기능, 범위(하는 것 · 안 하는 것), 정해진 결정, 일정 · 마감, 수치, 위험, 제약
- 같은 내용은 한 번만. 10 ~ 35개. 형식: {{"picks": [{{"n": 12, "type": ""}}]}}"""
DATE_WORD = re.compile(r"발표|마감|기한|일정|기간|시작|종료|완료|제출|까지")


def units_of(src):
    """원문을 [번호] 단위로 나눈다: 한 줄(표 한 행 · 목록 한 줄), 긴 줄은 문장으로. 글자는 원문 그대로(표시만 걷음)."""
    out, code = [], False
    for ln in src.splitlines():
        if ln.strip().startswith("```"):
            code = not code
            continue
        if code or re.fullmatch(r"\s*\|?[\s:\-|]+\|?\s*", ln):
            continue
        c = clean_line(ln)
        parts = [c] if len(c) <= 220 else [p for p in re.split(r"(?<=다\.)\s+|(?<=[.?!])\s+(?=\S)", c) if p]
        out += [p for p in parts if len(norm(p)) >= 8]
    return out


def extract_cards(files):
    cards, rejected = [], []
    for f in files:
        name = Path(f).name
        units = units_of(Path(f).read_text(encoding="utf-8"))
        numbered = "\n".join(f"[{i}] {u}" for i, u in enumerate(units, 1))
        try:
            got = chat_json(EXTRACT.format(types=", ".join(CARD_TYPES)), f"# 자료: {name}\n\n{numbered}", 3000, temperature=0.3).get("picks", [])
        except RuntimeError:
            got = []
        picked = {}
        for c in got:
            try:
                n = int(c.get("n"))
            except (TypeError, ValueError):
                rejected.append({"quote": str(c)[:60], "why": "번호가 아니다", "source": name}); continue
            if not 1 <= n <= len(units):
                rejected.append({"quote": str(n), "why": "없는 번호", "source": name}); continue
            if c.get("type") not in CARD_TYPES:
                rejected.append({"quote": units[n - 1][:60], "why": "종류가 목록에 없다", "source": name}); continue
            if len(picked) < 35:                        # 모델이 너무 많이 고르면 앞의 35개만(지시는 10 ~ 35개)
                picked.setdefault(n, c["type"])
        # 일정은 기획서의 뼈대라 코드가 챙긴다: 날짜와 일정 낱말이 함께 있는 줄
        dated = [i for i, u in enumerate(units, 1) if DATE.search(u) and (DATE_WORD.search(u) or len(DATE.findall(u)) >= 2)]
        dated = sorted(dated, key=lambda i: -len(DATE_WORD.findall(units[i - 1])))[:8]   # 마감 · 발표 같은 낱말이 많은 줄 먼저
        for n in dated:
            picked.setdefault(n, "날짜")
        for n in sorted(picked):
            u = units[n - 1]
            cards.append({"type": picked[n], "quote": u, "context": u, "source": name, "unit": n})
    # 중복 합치기: 같은 원문 줄, 또는 인용이 다른 카드 인용에 들어 있으면 하나만 남긴다
    kept = []
    for c in cards:
        nc, nq = norm(c["context"]), norm(c["quote"])
        if any(nc == norm(k["context"]) or nq in norm(k["quote"]) or norm(k["quote"]) in nq for k in kept):
            rejected.append({**c, "why": "중복"})
            continue
        kept.append(c)
    for i, c in enumerate(kept, 1):
        c["id"] = f"F{i}"
    return kept, rejected


# ---------- C · D. 기획 판단 ----------

PLAN = """너는 기획자다. 사실을 바꾸지 않고, 기획에 대한 판단만 한다.
입력: (1) 사실 카드(자료 원문 줄. 카드 번호 F1, F2 …) (2) 사용자가 준 아이디어(있으면) (3) 자료에 없어서 꼭 물어야 할 빈칸
할 일: 이 서비스의 기획서에 들어갈 내용을 JSON으로 낸다.

사실 규칙
- 사실(숫자 · 날짜 · 이름 · 정해진 결정)은 카드에 있는 것만 쓰고, 쓴 곳에 카드 번호를 basis 로 단다. basis 카드는 그 문장을 실제로 받쳐야 한다.
- 카드에 없는 숫자 · 날짜 · 기간 · 목표치를 만들지 않는다. 카드에 날짜가 없으면 schedule 은 [] 로 둔다.
- 결정 · 범위 카드와 어긋나는 기능 · 판단을 내지 않는다. «하지 않는다»고 정한 것을 기능으로 넣지 않는다.
- 다른 서비스 · 기존 방식에 대한 주장(«기존 X는 Y한다»)은 카드가 있을 때만. 없으면 이 서비스가 하는 일만 쓴다.
- 기댈 카드가 없는 기획 판단은 basis 를 ["아이디어"] 로 둔다.

기획 규칙
- 꼭 필요한 것만: problems 1 ~ 3, features 2 ~ 4(가장 중요한 것부터), scenes 2 ~ 4, proposals 2 ~ 4, risks 2 ~ 4.
- open_questions 3 ~ 7개: 사용자만 답할 수 있는 결정(대상 · 기간 · 인원 · 성공 기준 · 쓸 자료 · 범위 등). 조사하면 알 수 있는 질문은 넣지 않는다.
  (3)의 빈칸마다 slot 을 그 이름으로 단 질문을 하나씩 반드시 넣는다. 질문마다 왜 필요한지, 고를 수 있는 안 2 ~ 3개, 권장안.
  빈칸의 뜻: 대상 = 처음 쓸 사람 · 팀 / 기간 = 이 서비스를 만드는 일정과 마감(언제까지 무엇을 끝내나. 서비스 운영 기간이 아니다) /
  인원 = 만드는 사람 수와 역할 / 성공 기준 = 무엇을 재서 성공이라 하나 / 자료 = 서비스가 쓰거나 기획에 쓸 데이터 · 문서.
  선택지는 카드 · 아이디어에서 끌어낸 구체적인 안으로. 근거 없이 일반적인 숫자를 늘어놓지 않는다.
- assumptions: 정하지 않으면 기획서를 쓸 수 없어서 임시로 둔 것만. check_q 는 그것을 확인할 질문 번호(Q1 …).
- story 형식: «<누구>로서 <하고 싶은 일>을 하고 싶다. 그래야 <얻는 좋은 결과>». 결과는 그 사람이 얻는 이득이다.

문장 규칙
- 한국어 문어체(~다). 한자 · 중국어 문장부호 금지.
- 조사와 동사를 살린 완전한 문장으로 쓴다. 명사를 셋 넘게 조사 없이 잇지 않는다.
  나쁜 예: «예측 기반 마케팅 전략 수립이 가능해진다» / 좋은 예: «예측을 바탕으로 마케팅 전략을 세울 수 있다»
  나쁜 예: «요청 전달 실패 시 모든 기능 의미 상실» / 좋은 예: «요청이 제대로 전달되지 않으면 다른 기능도 쓸모가 없다»
- keyword 는 2 ~ 8자 낱말. 입력 · 결과는 20자 안쪽.
- leads: 절 1 ~ 7의 결론 한 문장씩(각 80자 안쪽, 서로 다르게, 이 서비스의 기능 이름이나 문제를 넣어서). 절: 1 한 장 요약, 2 핵심 기능, 3 배경, 4 사용 장면, 5 화면 구성, 6 개발 계획, 7 정할 것.

형식:
{"name": "", "one_liner": "<누구의> <무슨 문제를> 줄이려고 <무엇을> 만든다", "one_liner_basis": [],
 "users": [{"who": "", "basis": []}],
 "problems": [{"keyword": "", "detail": "", "basis": []}],
 "features": [{"keyword": "", "input": "", "output": "", "change": "무엇이 달라지나", "scope": "이번 범위 / 나중 / 정할 것", "basis": []}],
 "difference": {"text": "", "basis": []},
 "scenes": [{"who": "", "action": "", "service": "서비스가 하는 일", "feature": "기능 keyword", "basis": []}],
 "stories": [{"feature": "", "story": "", "check": "확인 기준", "basis": []}],
 "screens": [{"name": "", "parts": ["", ""], "status": "자료에 있음 / 제안", "basis": []}],
 "proposals": [{"text": "기획 판단", "basis": []}],
 "priorities": [{"order": 1, "what": "", "why": "", "basis": []}],
 "out_of_scope": [{"text": "", "basis": []}],
 "schedule": [{"what": "", "start": "YYYY-MM-DD", "end": "YYYY-MM-DD", "basis": []}],
 "risks": [{"risk": "", "response": "", "basis": []}],
 "assumptions": [{"text": "", "check_q": "Q1"}],
 "open_questions": [{"slot": "대상 / 기간 / 인원 / 성공 기준 / 자료 / 기타", "q": "", "why": "", "options": ["", ""], "recommended": "", "basis": []}],
 "leads": {"1": "", "2": "", "3": "", "4": "", "5": "", "6": "", "7": ""}}"""

FACT_KEYS = ["name", "one_liner", "users", "problems", "features", "difference", "scenes", "stories", "screens",
             "proposals", "priorities", "out_of_scope", "schedule", "risks"]   # 숫자 대조 대상(정할 것 · 가정은 선택지라 뺀다)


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


def pool_of(cards, idea):
    return norm(" ".join(c["context"] for c in cards) + " " + (idea or ""))


DATE = re.compile(r"\d{4}-\d{1,2}-\d{1,2}|\d{1,2}/\d{1,2}")


def date_ok(d, pool):
    """같은 날의 다른 표기도 인정한다: 2026-11-02 ↔ 2026-11-2 ↔ 11/2 (연도는 자료 어딘가에 있어야 함)."""
    if norm(d) in pool:
        return True
    m = re.fullmatch(r"(\d{4})-(\d{1,2})-(\d{1,2})", d)
    if not m:
        return False
    y, mo, da = m.group(1), int(m.group(2)), int(m.group(3))
    forms = [f"{y}-{mo:02d}-{da:02d}", f"{y}-{mo}-{da}", f"{mo}/{da}", f"{mo:02d}/{da:02d}"]
    return y in pool and any(norm(f) in pool for f in forms)


def bad_nums(t, pool):
    t = re.sub(r"\b[FQADS]\d+\b", "", t)
    bad = [d for d in DATE.findall(t) if not date_ok(d, pool)]         # 날짜는 통째로 있어야 한다
    t = DATE.sub(" ", t)
    return bad + [n for n in NUM.findall(t) if norm(n) not in pool and not re.fullmatch(r"[1-9]", n)]


def unbacked_compare(plan):
    dif = plan.get("difference", {}) or {}
    return bool(re.search(r"기존|다른 (서비스|도구)|타사|일반적인|그치지만|달리", str(dif.get("text", "")))) and \
        not any(str(b).startswith("F") for b in dif.get("basis", []) or [])


def missing_slots(cards):
    return [s for s, f in SLOTS.items() if not f(cards)]


DEFER = re.compile(r"시간이 남으면|보류|하지 않|안 한다|나중|제외|범위 밖")
GENERIC = {"담당", "기능", "서비스", "생성", "관리", "제공", "자동"}


def scope_conflicts(plan, cards):
    """«이번 범위»로 둔 기능이 자료에서 «시간이 남으면 · 보류 · 하지 않음»으로 정해져 있으면 (기능 번호, 카드, 구절).
    같은 구절(«/ . ;»로 나눈 조각) 안에 기능 이름과 미루는 말이 함께 있을 때만 본다."""
    out = []
    for i, f in enumerate(plan.get("features", []) or []):
        if "이번" not in str(f.get("scope", "")):
            continue
        words = [w for w in re.split(r"[\s()·/]+", str(f.get("keyword", ""))) if len(w) >= 2 and w not in GENERIC]
        for c in cards:
            for clause in re.split(r"\s/\s|[.;]\s", c["context"]):
                if words and all(w in clause for w in words) and DEFER.search(clause):
                    out.append((i, c["id"], clause.strip()[:60]))
    return out


def plan_issues(plan, cards, idea):
    """기획 판단 JSON에서 고칠 곳(칸 이름, 이유)."""
    ids, pool = {c["id"] for c in cards}, pool_of(cards, idea)
    out = []
    for key in FACT_KEYS:
        for t in all_texts(plan.get(key, "")):
            if bad_nums(t, pool):
                out.append((key, f"카드에 없는 숫자 {bad_nums(t, pool)}: «{t[:50]}»"))
    for key, val in plan.items():
        for t in all_texts(val):
            if HAN.search(t):
                out.append((key, f"한자 · 중국어 문장부호: «{t[:40]}»"))
        for item in (val if isinstance(val, list) else [val] if isinstance(val, dict) else []):
            if isinstance(item, dict):
                for b in item.get("basis", []) or []:
                    if b != "아이디어" and b not in ids:
                        out.append((key, f"없는 카드 번호 {b}"))
    vals = [v for v in plan.get("leads", {}).values() if v]
    if len(vals) != 7 or len(set(vals)) != len(vals) or any(len(v) > 100 for v in vals):
        out.append(("leads", "절 결론 7개가 모두 있고, 서로 다르고, 각 100자 안쪽이어야 한다"))
    qs = plan.get("open_questions", [])
    have = {str(q.get("slot", "")).strip() for q in qs}
    need = [s for s in missing_slots(cards) if s not in have]
    if need or len(qs) < 3:
        out.append(("open_questions", f"사용자가 정할 것이 모자라다. slot 이 {need} 인 질문을 하나씩 넣고 모두 3개 이상"))
    for q in qs:
        if str(q.get("slot", "")).strip() == "기간" and not re.search(r"개발|만들|마감|완성|끝내|언제까지|일정|출시 ?전", str(q.get("q", ""))):
            out.append(("open_questions", f"slot 기간 질문은 서비스를 만드는 일정 · 마감을 물어야 한다(운영 기간이 아니다): «{str(q.get('q', ''))[:40]}»"))
    if L1 := plan.get("leads", {}).get("1"):
        if any(norm(L1) == norm(str(a.get("text", ""))) for a in plan.get("assumptions", [])):
            out.append(("leads", "1절 결론이 가정 문장과 같다. 서비스가 무엇을 왜 하는지 한 문장으로"))
    for k, p in prose_fields(plan).items():             # 명사만 이어 붙인 문장은 다시 쓴다
        t = get_in(plan, p)
        if k.startswith(PROSE_KEYS) and not k.endswith(".check") and isinstance(t, str) and noun_chain(t) >= 4:
            out.append((p[0], f"{k} 이 명사만 이어 붙인 문장이다(조사 없이 낱말 {noun_chain(t)}개). 조사와 동사를 살린 완전한 문장으로: «{t[:50]}»"))
    for i, cid, clause in scope_conflicts(plan, cards):
        out.append(("features", f"features[{i}] 을 «이번 범위»로 뒀지만 {cid} 는 «{clause}». scope 를 자료대로 «나중»으로"))
    for k, v in (plan.get("leads", {}) or {}).items():
        if bad_nums(str(v), pool_of(cards, idea)):
            out.append(("leads", f"절 {k} 결론에 카드에 없는 숫자 {bad_nums(str(v), pool_of(cards, idea))}"))
    if unbacked_compare(plan):
        out.append(("difference", "다른 서비스 · 기존 방식에 대한 주장인데 받치는 카드가 없다. 이 서비스가 하는 일만 쓴다"))
    if not re.search(r"줄이|해결|덜|막|돕", plan.get("one_liner", "")):
        out.append(("one_liner", "한 줄 소개에 해결할 문제가 드러나지 않는다"))
    for key, n in LIMITS.items():
        if len(plan.get(key, []) or []) > n:
            out.append((key, f"{n}개 이하로 줄인다(가장 중요한 것만)"))
    return list(dict.fromkeys(out))


def fix_fields(plan, user, issues, log):
    for key in dict.fromkeys(k for k, _ in issues):
        whys = "; ".join(w for k, w in issues if k == key)
        try:
            patch = chat_json(PLAN, user + f"\n\n# 이미 쓴 기획(JSON)\n{json.dumps(plan, ensure_ascii=False)[:9000]}\n\n"
                              f"«{key}» 칸에 문제가 있다: {whys}\n«{key}» 칸만 고쳐서 {{\"{key}\": …}} 형식으로 낸다.", 3000)
        except RuntimeError:
            continue
        if key in patch and type(patch[key]) is type(plan.get(key, patch[key])):
            plan[key] = patch[key]; log["fixed"] += 1


def enforce(plan, cards, idea):
    """보정 뒤에도 남은 것은 코드가 지운다. 지운 것은 기록으로 남긴다."""
    pool, dropped = pool_of(cards, idea), []
    for s in plan.get("schedule", []) or []:            # 일정은 날짜 하나씩: 확인 안 된 날짜만 비운다(항목 통째로 지우면 기간이 잘못 줄어든다)
        for k in ("start", "end"):
            if s.get(k) and (not re.fullmatch(r"\d{4}-\d{1,2}-\d{1,2}", str(s[k])) or not date_ok(str(s[k]), pool)):
                dropped.append(f"schedule.{k}: {s[k]} «{s.get('what', '')[:30]}»"); s[k] = ""
        if not s.get("start") and s.get("end"):
            s["start"] = s["end"]
        elif s.get("start") and not s.get("end"):
            s["end"] = s["start"]
    plan["schedule"] = [s for s in plan.get("schedule", []) or [] if s.get("start")]
    for key in FACT_KEYS:
        val = plan.get(key)
        if isinstance(val, list):
            keep = []
            for it in val:
                bad = [n for t in all_texts(it) for n in bad_nums(t, pool)]
                (dropped.append(f"{key}: {bad} «{' '.join(all_texts(it))[:60]}»") if bad else keep.append(it))
            plan[key] = keep
    for key, val in plan.items():                       # 한자가 섞인 항목은 지운다
        if isinstance(val, list):
            keep = [it for it in val if not any(HAN.search(t) for t in all_texts(it))]
            dropped += [f"{key}: 한자 «{' '.join(all_texts(it))[:40]}»" for it in val if it not in keep]
            plan[key] = keep
    for i, cid, clause in scope_conflicts(plan, cards):     # 범위는 자료가 정한 대로
        f = plan["features"][i]
        dropped.append(f"features[{i}].scope: 이번 범위 → 나중({cid} «{clause}»)")
        f["scope"] = f"나중({cid})"
    for k, v in list((plan.get("leads", {}) or {}).items()):
        if bad_nums(str(v), pool):
            dropped.append(f"leads.{k}: 근거 없는 숫자 «{str(v)[:40]}»"); plan["leads"][k] = ""
    if unbacked_compare(plan):
        dropped.append(f"difference: 근거 없는 비교 «{str(plan['difference'].get('text', ''))[:40]}»")
        plan["difference"] = {"text": "비교할 서비스는 정할 것", "basis": []}
    for key, n in LIMITS.items():
        if len(plan.get(key, []) or []) > n:
            dropped +=[f"{key}: 개수 초과 «{' '.join(all_texts(x))[:40]}»" for x in plan[key][n:]]
            plan[key] = plan[key][:n]
    return dropped


JUDGE = """너는 기획서 검토자다. 아래 «규칙 카드»(자료에서 확인된 결정 · 범위 · 제약)와 «기획 항목»을 대조한다.
문제로 볼 것은 두 가지뿐이다.
1. 어긋남: 항목이 규칙 카드와 반대된다(하지 않기로 한 것을 한다, 정해진 것과 다르게 쓴다)
2. 근거 틀림: 항목이 단 basis 카드가 그 항목의 내용을 받치지 않는다
확실한 것만 낸다. 문제가 없으면 빈 목록. 형식: {"problems": [{"item": "features[0]", "card": "F3", "kind": "어긋남 / 근거 틀림", "why": ""}]}"""


def judge(plan, cards):
    rules = [c for c in cards if c["type"] in RULE_TYPES]
    items = {}
    for key in ("features", "difference", "proposals", "priorities", "scenes", "risks", "stories"):
        val = plan.get(key)
        for i, it in enumerate(val if isinstance(val, list) else [val] if val else []):
            items[f"{key}[{i}]" if isinstance(val, list) else key] = it
    if not rules or not items:
        return []
    card_txt = "\n".join(f"{c['id']} [{c['type']}] {c['context']}" for c in cards)
    try:
        got = chat_json(JUDGE, f"# 카드\n{card_txt}\n\n# 기획 항목\n{json.dumps(items, ensure_ascii=False)}", 2000, temperature=0.2).get("problems", [])
    except RuntimeError:
        return []
    ids = {c["id"] for c in cards}
    return [p for p in got if isinstance(p, dict) and p.get("item") in items and p.get("card") in ids]


def make_plan(cards, idea):
    card_txt = "\n".join(f"{c['id']} [{c['type']}] {c['context']}" for c in cards) or "(카드 없음 — 자료가 없다. 아이디어만으로 판단하고, 정할 것을 넉넉히 모은다)"
    user = f"# 사실 카드\n{card_txt}\n\n# 아이디어\n{idea or '(없음)'}\n\n# 자료에 없어서 꼭 물어야 할 빈칸\n{', '.join(missing_slots(cards)) or '(없음)'}"
    drafts = []                                         # 세 판 써서 코드 검사에 덜 걸린 판을 고른다(범위 어긋남은 무겁게)
    for _ in range(int(__import__("os").environ.get("PLAN_DRAFTS", "3"))):
        try:
            d = chat_json(PLAN, user, 7000)
        except RuntimeError:
            continue
        drafts.append((len(plan_issues(d, cards, idea)) + 3 * len(scope_conflicts(d, cards)), d))
    if not drafts:
        raise RuntimeError("기획 초안을 받지 못했다")
    plan = min(drafts, key=lambda x: x[0])[1]
    log = {"issues_before": [], "fixed": 0, "draft_scores": [s for s, _ in drafts]}
    for _ in range(2):                                  # 틀린 칸만 다시 받는다(최대 2바퀴)
        issues = plan_issues(plan, cards, idea)
        if not issues:
            break
        log["issues_before"].append([w[:60] for _, w in issues])
        fix_fields(plan, user, issues, log)
    found = judge(plan, cards)                          # D2. 결정 · 범위 카드와 대조(한 바퀴)
    log["judge"] = [f"{p['item']} {p.get('kind', '')} {p['card']}: {str(p.get('why', ''))[:60]}" for p in found]
    if found:
        fix_fields(plan, user, [(p["item"].split("[")[0], f"{p['item']}이(가) {p['card']}와 {p.get('kind', '')}: {p.get('why', '')}") for p in found], log)
    log["dropped"] = enforce(plan, cards, idea)
    log["issues_after"] = [w[:60] for _, w in plan_issues(plan, cards, idea)]
    return plan, log


# ---------- D3. 문장 다듬기 ----------

POLISH = """너는 한국어 문장을 다듬는 편집자다. 내용은 그대로 두고 문장만 고친다.
- 사람이 소리 내어 읽어 한 번에 이해되게. 명사만 이어 붙인 말은 동사로 푼다(«자동 전환 수행» → «자동으로 바꾼다»)
- 번역투 · 군더더기를 뺀다(«~를 통해», «~에 있어», «~함으로써», «~하는 것이 가능하다»)
- 문어체(~다). «~함 · ~음»으로 끝난 짧은 말은 그 꼴을 유지한다
- 숫자 · 날짜 · 이름 · 카드 번호(F1 등)는 글자 하나 바꾸지 않는다. 없던 내용을 넣지 않는다
- 줄이지 않는다. 조사(은 · 는 · 이 · 가 · 을 · 를 · 에 · 로)를 빼고 낱말만 늘어놓은 메모 꼴로 만들지 않는다. 길이는 원래와 비슷하게
  나쁜 예: «요청 전달 실패 시 모든 기능 의미 상실한다» / 좋은 예: «요청이 제대로 전달되지 않으면 다른 기능도 쓸모가 없다»
- «~로서»로 시작하는 스토리 문장은 «<누구>로서 <하고 싶은 일>을 하고 싶다. 그래야 <그 사람이 얻는 이득>» 꼴로, 뒤 문장이 앞 문장의 이유가 되게
- 고칠 것이 없으면 그대로 둔다
입력과 같은 키(s1, s2 …)로 {"s1": "고친 문장", …} JSON 하나를 낸다. 키를 빼거나 바꾸지 않는다."""


def prose_fields(plan):
    ref = {"one_liner": ("one_liner",), "difference.text": ("difference", "text")}
    for k in ("1", "2", "3", "4", "5", "6", "7"):
        ref[f"leads.{k}"] = ("leads", k)
    for key, subs in {"problems": ("detail",), "features": ("change",), "stories": ("story", "check"), "proposals": ("text",),
                      "priorities": ("why",), "risks": ("risk", "response"), "scenes": ("action", "service")}.items():
        for i, it in enumerate(plan.get(key, []) or []):
            for s in subs:
                if isinstance(it, dict) and it.get(s):
                    ref[f"{key}.{i}.{s}"] = (key, i, s)
    return ref


def get_in(x, path):
    for p in path:
        x = x[p] if isinstance(x, list) else x.get(p, "") if isinstance(x, dict) else ""
    return x


def set_in(x, path, v):
    for p in path[:-1]:
        x = x[p]
    x[path[-1]] = v


JOSA = re.compile(r"(은|는|이|가|을|를|에|에서|에게|로|으로|와|과|의|도|만|까지|부터|보다|처럼|면|고|며|서|지만|는데|니까|려고|도록)[.,!?»”)]*$")


def josa_ratio(s):
    """어절 가운데 조사 · 연결 어미로 끝나는 비율. 명사만 이어 붙인 메모 꼴이면 낮다."""
    words = [w for w in re.split(r"\s+", s.strip()) if re.search(r"[가-힣]", w)]
    return sum(bool(JOSA.search(w)) for w in words) / max(len(words), 1)


ENDING = re.compile(r"(은|는|이|가|을|를|에|의|로|와|과|도|만|서|고|며|면|게|지|어|아|여|해|져|워|된|한|할|될|인|던|운|울|른|다|요|까|나|든|께|랑|야)[.,!?»”)]*$")
PROSE_KEYS = ("one_liner", "difference.text", "leads.", "problems.", "stories.", "proposals.")


def noun_chain(s):
    """조사 · 어미 없이 이어진 낱말 수의 최댓값. 4 이상이면 «예측 기반 마케팅 전략 수립이»처럼 명사만 이어 붙인 문장."""
    run = best = 0
    for w in re.split(r"[\s,·/()]+", s.strip()):
        if not re.search(r"[가-힣A-Za-z]", w):
            continue
        run = 0 if ENDING.search(w) else run + 1
        best = max(best, run)
    return best


def polish(plan):
    ref = {k: p for k, p in prose_fields(plan).items() if isinstance(get_in(plan, p), str) and get_in(plan, p).strip()}
    keys = list(ref)
    src = {f"s{i}": get_in(plan, ref[k]) for i, k in enumerate(keys, 1)}
    try:
        got = chat_json(POLISH, json.dumps(src, ensure_ascii=False, indent=0), 5000, temperature=0.3)
    except RuntimeError:
        return {"accepted": 0, "rejected": ["JSON 을 받지 못했다"]}
    if isinstance(got.get("result"), dict):
        got = got["result"]
    ok, bad = 0, []
    for i, k in enumerate(keys, 1):
        old, new = src[f"s{i}"], str(got.get(f"s{i}", "")).strip()
        why = None
        if not new or new == old:
            why = "그대로"
        elif sorted(NUM.findall(new)) != sorted(NUM.findall(old)) or sorted(FREF.findall(new)) != sorted(FREF.findall(old)):
            why = "숫자 · 카드 번호가 바뀜"
        elif HAN.search(new) or "\n" in new or "#" in new:
            why = "다른 문자 · 줄바꿈"
        elif not (0.7 * len(old) <= len(new) <= 1.3 * len(old) + 10):
            why = "길이가 크게 바뀜"
        elif josa_ratio(new) < josa_ratio(old) - 0.12 or noun_chain(new) > max(noun_chain(old), 3):
            why = f"조사가 줄어 명사만 이어 붙인 꼴({josa_ratio(old):.2f} → {josa_ratio(new):.2f})"
        if why:
            bad.append(f"{k}: {why}")
        else:
            set_in(plan, ref[k], new); ok += 1
    return {"accepted": ok, "of": len(keys), "unchanged": sum(b.endswith("그대로") for b in bad),
            "rejected": [b for b in bad if not b.endswith("그대로")]}


# ---------- E. 문서 만들기(코드) ----------

def cite(b):
    b = [x for x in (b or []) if x]
    if not b:
        return ""
    return " [" + ", ".join("제안" if x == "아이디어" else x for x in b) + "]"


def esc(s):
    return str(s).replace("|", "/").replace("\n", " ").strip()


def label(s, n=34):
    s = re.sub(r"[;#]", "", str(s).replace('"', "'")).strip()
    return s if len(s) <= n else s[:n - 1].rstrip() + "…"


def render(plan, cards, idea, sources):
    L = plan.get("leads", {})
    lead = lambda n: f"**{L.get(str(n), '').strip().strip('*')}**\n" if L.get(str(n)) else ""
    qs = plan.get("open_questions", [])
    slot_d = {str(q.get("slot", "")).strip(): f"D{i}" for i, q in enumerate(qs, 1)}
    by_id = {c["id"]: c for c in cards}
    how = ("[F번호]는 자료에서 원문으로 확인한 사실(맨 끝 «사실 카드»), " if cards else "자료가 없어 사실 카드는 없다. ") + \
          "[제안]은 기획 판단, [A번호]는 가정, [D번호]는 사용자가 정할 것이다."
    out = [f"# {plan.get('name', '기획서')} 기획서", "",
           f"기준일: {TODAY} · 상태: 초안 · 근거: {', '.join(sources) if sources else '아이디어 한 줄(자료 없음)'}", "",
           f"> {plan.get('one_liner', '')}{cite(plan.get('one_liner_basis'))}", "", f"읽는 법: {how}", ""]
    if plan.get("assumptions"):
        out += ["| 가정 | 내용 | 확인할 것 |", "|---|---|---|"]
        for i, a in enumerate(plan["assumptions"], 1):
            q = re.sub(r"Q(\d+)", r"D\1", str(a.get("check_q", "")))
            out.append(f"| A{i} | {esc(a.get('text', ''))} | {q} |")
        out.append("")
    # 1
    probs, feats = plan.get("problems", []), plan.get("features", [])
    sched = [s for s in plan.get("schedule", []) if s.get("start")]
    period = f"{min(s['start'] for s in sched)} ~ {max((s.get('end') or s['start']) for s in sched)}" if sched \
        else f"정할 것({slot_d['기간']})" if "기간" in slot_d else "정할 것"
    users = " · ".join(esc(u.get("who", "")) for u in plan.get("users", [])) or (f"정할 것({slot_d['대상']})" if "대상" in slot_d else "정할 것")
    out += ["## 1. 한 장 요약", "", lead(1), "| 항목 | 내용 |", "|---|---|",
            f"| 이름 | {esc(plan.get('name', ''))} |",
            f"| 해결할 문제 | {' · '.join(esc(p.get('keyword', '')) for p in probs)} |",
            f"| 대상 | {users} |",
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
        out += [f'    I{i}["{label(f.get("input", ""), 24)}"] --> K{i}["{label(f.get("keyword", ""))}"]',
                f'    K{i} --> O{i}["{label(f.get("output", ""), 24)}"]']
    out += ["```", "", "### 사용자 스토리", "", "| 기능 | 스토리 | 확인 기준 |", "|---|---|---|"]
    for s in plan.get("stories", []):
        out.append(f"| {esc(s.get('feature', ''))} | {esc(s.get('story', ''))}{cite(s.get('basis'))} | {esc(s.get('check', ''))} |")
    # 3
    out += ["", "## 3. 배경", "", lead(3), "**해결할 문제**", ""]
    out += [f"- **{p.get('keyword', '')}**: {p.get('detail', '')}{cite(p.get('basis'))}" for p in probs]
    used = [b for p in probs for b in (p.get("basis") or [])] + list(plan.get("one_liner_basis") or []) + list(plan.get("difference", {}).get("basis") or [])
    shown = [by_id[b] for b in dict.fromkeys(used) if b in by_id][:6]
    out += ["", "**자료에서 확인한 사실**", ""]
    out += [f"- «{c['quote']}» [{c['id']}]" for c in shown] or \
           (["- 위 문제를 받치는 카드는 맨 끝 «사실 카드»에 있다."] if cards else ["- 자료가 없어 확인한 사실이 없다. 근거로 모을 것은 7절에 있다."])
    out += ["", "**기획 판단**", ""] + [f"- {p.get('text', '')}{cite(p.get('basis'))}" for p in plan.get("proposals", [])]
    # 4
    out += ["", "## 4. 사용 장면", "", lead(4), "| 누가 | 하는 일 | 서비스가 하는 일 | 기능 |", "|---|---|---|---|"]
    for s in plan.get("scenes", []):
        out.append(f"| {esc(s.get('who', ''))} | {esc(s.get('action', ''))} | {esc(s.get('service', ''))}{cite(s.get('basis'))} | {esc(s.get('feature', ''))} |")
    whos = list(dict.fromkeys(label(s.get("who", "사용자"), 20) for s in plan.get("scenes", [])))
    out += ["", "```mermaid", "sequenceDiagram"] + [f"    actor U{i} as {w}" for i, w in enumerate(whos, 1)] + ["    participant S as 서비스"]
    for s in plan.get("scenes", []):
        u = f"U{whos.index(label(s.get('who', '사용자'), 20)) + 1}"
        out += [f"    {u}->>S: {label(s.get('action', ''), 30)}", f"    S-->>{u}: {label(s.get('service', ''), 30)}"]
    out += ["```", ""]
    # 5
    scr = plan.get("screens", [])
    out += ["## 5. 화면 구성", "", lead(5)]
    if scr:
        given = lambda s: "자료" in str(s.get("status", "")) and any(b in by_id for b in (s.get("basis") or []))
        out += ["| 화면 | 들어가는 것 | 상태 |", "|---|---|---|"]
        out += [f"| {esc(s.get('name', ''))} | {esc(' · '.join(s.get('parts', [])))} | {'자료에 있음' + cite(s.get('basis')) if given(s) else '제안'} |" for s in scr]
        out += ["", "```mermaid", "flowchart LR", f'    APP["{label(plan.get("name", "서비스"))}"]']
        for i, s in enumerate(scr, 1):
            out.append(f'    APP --> S{i}["{label(s.get("name", ""))}"]')
            for j, p in enumerate(s.get("parts", [])[:4], 1):
                out.append(f'    S{i} --> S{i}P{j}["{label(p, 24)}"]')
        out += ["    classDef given fill:#dcfce7,stroke:#15803d", "    classDef proposed fill:#fef3c7,stroke:#b45309,stroke-dasharray:5 3"]
        out += [f"    class S{i} {'given' if given(s) else 'proposed'}" for i, s in enumerate(scr, 1)]
        out += ["```", "", "초록은 자료에 있는 화면, 노랑 점선은 기획 제안이다."]
    else:
        out.append("자료에 화면 정보가 없다. 화면 구성은 7절에서 정한다.")
    # 6
    out += ["", "## 6. 개발 계획", "", lead(6), "| 순서 | 무엇 | 왜 |", "|---|---|---|"]
    out += [f"| {p.get('order', '')} | {esc(p.get('what', ''))} | {esc(p.get('why', ''))}{cite(p.get('basis'))} |" for p in plan.get("priorities", [])]
    if plan.get("out_of_scope"):
        out += ["", "**이번에 하지 않는 것**", ""] + [f"- {o.get('text', '')}{cite(o.get('basis'))}" for o in plan.get("out_of_scope", [])]
    if sched:
        out += ["", "```mermaid", "gantt", "    dateFormat YYYY-MM-DD", "    axisFormat %m/%d", "    section 일정"]
        for i, s in enumerate(sched, 1):
            out.append(f"    {label(s.get('what', '')).replace(':', ' ')} :s{i}, {s['start']}, {s.get('end') or s['start']}")
        out += ["```"]
    else:
        out += ["", f"일정은 자료에 없다. {slot_d.get('기간', '7절')}에서 정한다."]
    out += ["", "### 위험과 대응", "", "| 위험 | 대응 |", "|---|---|"]
    out += [f"| {esc(r.get('risk', ''))} | {esc(r.get('response', ''))}{cite(r.get('basis'))} |" for r in plan.get("risks", [])]
    # 7
    out += ["", "## 7. 정할 것 — 사용자가 채울 칸", "", lead(7), "| 번호 | 정할 것 | 왜 필요한가 | 고를 수 있는 안 | 권장 |", "|---|---|---|---|---|"]
    for i, q in enumerate(qs, 1):
        out.append(f"| D{i} | {esc(q.get('q', ''))} | {esc(q.get('why', ''))} | {esc(' / '.join(q.get('options', [])))} | {esc(q.get('recommended', ''))} |")
    doc = "\n".join(x for x in out if x is not None) + "\n"
    cited = [by_id[r] for r in dict.fromkeys(FREF.findall(doc)) if r in by_id]
    if cited:
        cited.sort(key=lambda c: int(c["id"][1:]))
        doc += "\n" + "\n".join(["## 사실 카드 (본문이 인용한 것만 · 자료 원문 그대로)", "", "| 번호 | 원문 | 출처 |", "|---|---|---|"] +
                                [f"| {c['id']} | «{esc(c['context'])}» | {c['source']} |" for c in cited]) + "\n"
    return doc


# ---------- F. 문서 검사(코드, 어느 자료에나 같음) ----------

def doc_check(doc, cards, idea):
    ids = {c["id"] for c in cards}
    pool = pool_of(cards, idea) + norm(TODAY)
    body = re.sub(r"```mermaid.*?```", "", doc, flags=re.S).split("## 사실 카드")[0]
    issues = []
    if re.findall(r"^## (\d)\.", body, flags=re.M) != [str(i) for i in range(1, 8)]:
        issues.append("1 ~ 7절이 순서대로 한 번씩 있지 않다")
    for ref in set(FREF.findall(body)):
        if ref not in ids:
            issues.append(f"없는 카드 번호 {ref}")
    for line in body.splitlines():
        if line.startswith(("기준일", "#", "|---")) or re.match(r"\|\s*(A|D)\d+\s*\|", line):
            continue
        bad = bad_nums(re.sub(r"\d+\.\s|\d+절", "", line), pool)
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
            "cited_ratio": round(len(cited) / max(len(sentences), 1), 2), "chars": len(body),
            "appendix_rows": doc.split("## 사실 카드")[1].count("\n| F") if "## 사실 카드" in doc else 0}


# ---------- 실행 ----------

def run(case):
    t0 = time.perf_counter(); s0 = dict(STATS)
    files = [str(ROOT / f) for f in case.get("files", [])]
    cards, rejected = extract_cards(files) if files else ([], [])
    plan, plog = make_plan(cards, case.get("idea"))
    plog["polish"] = polish(plan)
    doc = render(plan, cards, case.get("idea"), [Path(f).name for f in files])
    chk = doc_check(doc, cards, case.get("idea"))
    out_dir = HERE / "out"; out_dir.mkdir(exist_ok=True)
    (out_dir / f"{case['name']}.md").write_text(doc, encoding="utf-8", newline="\n")
    (out_dir / f"{case['name']}.plan.json").write_text(json.dumps({"case": case, "cards": cards, "rejected": rejected, "plan": plan}, ensure_ascii=False, indent=1), encoding="utf-8")
    log = {"case": case["name"], "sec": round(time.perf_counter() - t0, 1), "calls": STATS["calls"] - s0["calls"],
           "cards": len(cards), "rejected": len(rejected), "plan_fix": plog, "open_questions": len(plan.get("open_questions", [])),
           "assumptions": len(plan.get("assumptions", [])), "proposals": len(plan.get("proposals", [])), **chk}
    print(json.dumps(log, ensure_ascii=False), flush=True)
    return log


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1] == "--render":                       # 모델 없이 문서만 다시(렌더러 고친 뒤 확인용)
        j = json.loads((HERE / "out" / f"{sys.argv[2]}.plan.json").read_text(encoding="utf-8"))
        files = [str(ROOT / f) for f in j["case"].get("files", [])]
        doc = render(j["plan"], j["cards"], j["case"].get("idea"), [Path(f).name for f in files])
        (HERE / "out" / f"{sys.argv[2]}.md").write_text(doc, encoding="utf-8", newline="\n")
        print(json.dumps(doc_check(doc, j["cards"], j["case"].get("idea")), ensure_ascii=False))
        sys.exit()
    if sys.argv[1] == "--polish":                       # 이미 만든 기획(out/)의 문장 다듬기만 지금 켜 둔 모델로 다시 → out-polish/
        src_dir, dst = HERE / "out", HERE / "out-polish"; dst.mkdir(exist_ok=True)
        model = json.loads(urllib.request.urlopen(API + "/models", timeout=30).read())["data"][0]["id"]
        logs = []
        for f in sorted(src_dir.glob("*.plan.json")):
            name = f.name[:-len(".plan.json")]
            if sys.argv[2] != "all" and name not in sys.argv[2].split(","):
                continue
            j = json.loads(f.read_text(encoding="utf-8"))
            before = json.loads(json.dumps(j["plan"], ensure_ascii=False))
            t0 = time.perf_counter()
            try:
                res = polish(j["plan"])
            except Exception as e:
                res = {"error": f"{type(e).__name__}: {e}"}
            changed = [{"key": k, "before": get_in(before, p), "after": get_in(j["plan"], p)}
                       for k, p in prose_fields(before).items() if get_in(before, p) != get_in(j["plan"], p)]
            files = [str(ROOT / x) for x in j["case"].get("files", [])]
            doc = render(j["plan"], j["cards"], j["case"].get("idea"), [Path(x).name for x in files])
            (dst / f"{name}.md").write_text(doc, encoding="utf-8", newline="\n")
            (dst / f"{name}.changes.json").write_text(json.dumps(changed, ensure_ascii=False, indent=1), encoding="utf-8")
            logs.append({"case": name, "model": model, "sec": round(time.perf_counter() - t0, 1), **res})
            print(json.dumps(logs[-1], ensure_ascii=False), flush=True)
        (dst / "log.json").write_text(json.dumps(logs, ensure_ascii=False, indent=1), encoding="utf-8")
        sys.exit()
    cases = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
    pick = sys.argv[1]                                  # all, 사례 이름, 또는 쉼표로 여러 개
    names = pick.split(",")
    logs = []
    for c in cases:
        if pick == "all" or c["name"] in names:
            try:
                logs.append(run(c))
            except Exception as e:                      # 한 사례가 실패해도 나머지는 돈다
                print(json.dumps({"case": c["name"], "error": f"{type(e).__name__}: {e}"}, ensure_ascii=False), flush=True)
                logs.append({"case": c["name"], "error": str(e)})
    pick = "all" if pick == "all" else "part"
    (HERE / "out" / f"log-{pick}.json").write_text(json.dumps(logs, ensure_ascii=False, indent=1), encoding="utf-8")
