"""30B-A3B 발전 3단계: 4차에서 깨진 곳을 막는다. 로컬 전용 시험.

    python agency4.py <라벨> [N]      예: python agency4.py qwen3-30b-a3b 3
결과: ../server-runs/기획서-<라벨>-step3-c1..cN.md, ../기획서-<라벨>-step3-best.md, agency4-<라벨>.json

4차(agency3)와 다른 점
- 보정 결과를 그대로 넣지 않는다. 표 행은 같은 열 수의 표 행만, 결론은 굵은 한 줄만, 스토리는 «|» 줄만 받는다.
  (4차에서는 모델이 문서 전체를 다시 써 보낸 것을 받아, 표 가운데에 제목 줄과 두 번째 문서가 들어갔다)
- 구조 검사: 제목 한 번, 1 ~ 7절이 순서대로 한 번씩, 표 열 수 일정, 끊긴 줄
- 내용 검사 추가: 한자 · 중국어 문장부호, 가정 표의 절 번호(1 ~ 7), 굵은 결론 길이, PRD에 근거가 있는데 «근거 없음»,
  도면 라벨의 용어 범위, PRD에 날짜가 있는데 날짜 없는 일정
"""
import json, re, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

HERE = Path(__file__).parent
PROJECT = HERE.parents[2]
RUNS = HERE.parent / "server-runs"
API = "http://127.0.0.1:8210/v1"
CHECK = Path.home() / ".claude/skills/planning-doc/check_mermaid.py"
UNIT = r"(?:%|GB|MB|초|분|명|원|개|회|시간|일|주|건|배|토큰)"
HAN = re.compile(r"[一-鿿、。]")
PERIOD = ("10-20", "10/20", "10월 20")
FEEDBACK = """10/21 강사 피드백 요점:
- 한 줄 소개에 «어떤 문제를 해결하려고 만드는지»를 넣는다
- 핵심 기능은 긴 설명보다 «통역 · 문서화» 두 키워드로 먼저 제시한다
- 모든 설명은 두괄식 · 키워드 중심으로 쓴다. 권장 구성: 표지 → 핵심 기능 → 배경 → 개발 계획"""
ASK = ("위 자료(PRD와 강사 피드백)로 «AI Agency» 기획서를 써라. 사용자에게 되물을 수 없으므로 자료에 없는 것만 가정 표에 적고 진행한다. "
       "기준일은 2026-10-22, 근거는 «PRD 10/21판 · 10/21 강사 피드백».")
EXTRA_RULES = """
## 추가 규칙
- 한국어만 쓴다. 한자와 중국어 문장부호(。、)를 쓰지 않는다.
- 가정 표의 «영향받는 곳»은 이 기획서의 절 번호(1 ~ 7절)로 쓴다. 자료(PRD)의 절 번호를 쓰지 않는다.
- 각 절의 굵은 결론은 한 문장, 100자 안쪽이다.
- 자료에 근거 수치와 날짜가 있으면 그대로 쓴다(«근거 없음», «날짜 미정»으로 두지 않는다). 수치는 자료의 뜻 그대로 옮긴다.
- 도면 라벨에서도 용어집의 연결을 지킨다(통역 = S3 · S4, 문서화 = S1 · S2). 2절 표의 통역 행은 S3 · S4를, 문서화 행은 S1 · S2를 모두 담는다.
- 화면(IA)은 용어집의 «앱 화면»에 있는 것만 쓴다. 자료에 없는 화면(로그인, 직군별 홈 등)을 만들지 않는다.
- 일정은 용어집의 «일정»대로 그린다. 2026-11-02 뒤로 넘기지 않는다.
- 같은 문장을 두 번 쓰지 않는다(절 결론, 표 칸 모두). 한글 낱말 안에 영문을 섞지 않는다.
"""
STATS = {"calls": 0, "sec": 0.0, "completion_tokens": 0}


def chat(system, user, max_tokens):
    model = json.loads(urllib.request.urlopen(API + "/models", timeout=30).read())["data"][0]["id"]
    body = {"model": model, "temperature": 0.7, "top_p": 0.8, "top_k": 20, "min_p": 0, "max_tokens": max_tokens,
            "messages": ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": user}],
            "chat_template_kwargs": {"enable_thinking": False}}
    t = time.perf_counter()
    req = urllib.request.Request(API + "/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
    j = json.loads(urllib.request.urlopen(req, timeout=1800).read())
    STATS["calls"] += 1; STATS["sec"] += time.perf_counter() - t; STATS["completion_tokens"] += j["usage"]["completion_tokens"]
    text = re.sub(r"<think>.*?</think>", "", j["choices"][0]["message"].get("content") or "", flags=re.S).strip()
    return re.sub(r"^```(?:markdown|md)?\s*\n(.*)\n```\s*$", r"\1", text, flags=re.S), model


def mermaid_errors(doc):
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
        f.write(doc)
    out = subprocess.run(["uv", "run", "--no-project", "--with", "playwright", "python", str(CHECK), f.name],
                         capture_output=True, text=True, encoding="utf-8").stdout
    return {int(m.group(1)) - 1: m.group(2) for m in re.finditer(r"도면 (\d+) \([^)]*\): 오류 — (.*)", out)}


def blocks(doc):
    return list(re.finditer(r"```mermaid\s*\n(.*?)```", doc, flags=re.S))


def section(body, n):
    m = re.search(rf"^## {n}\.[^\n]*\n(.*?)(?=^## |\Z)", body, flags=re.M | re.S)
    return m.group(1) if m else ""


def structure_issues(doc):
    """고칠 수 없는(점수로만 거르는) 구조 문제."""
    out = []
    body = re.sub(r"```mermaid.*?```", "", doc, flags=re.S)
    if len(re.findall(r"^# ", body, flags=re.M)) != 1:
        out.append("제목(# )이 한 번이 아니다")
    if re.findall(r"^## (\d)\.", body, flags=re.M) != [str(i) for i in range(1, 8)]:
        out.append("1 ~ 7절이 순서대로 한 번씩 있지 않다")
    for tbl in re.findall(r"(?:^\|[^\n]*\n?)+", body, flags=re.M):     # 붙어 있는 표 행 묶음마다 열 수가 같은가
        counts = {l.strip().count("|") for l in tbl.strip().splitlines()}
        if len(counts) > 1:
            out.append(f"표 열 수가 행마다 다르다: {tbl.strip().splitlines()[0][:40]}")
    for l in body.splitlines():
        s = l.strip()
        if s and not s.startswith("|") and s.endswith(("·", "(", ",")):
            out.append(f"끊긴 줄: {s[-40:]}")
    return out


def line_issues(doc, prd):
    """(줄, 이유) — 줄 하나만 다시 쓰면 고칠 수 있는 문제."""
    body = re.sub(r"```mermaid.*?```", "", doc, flags=re.S)
    norm = lambda x: re.sub(r"\s", "", x)
    sec1, sec3 = section(body, 1), section(body, 3)
    head = body.split("## 1.", 1)[0]
    out = []
    for line in body.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if line in sec1 and re.match(r"\|\s*기간[^|]*\|", s) and not any(k in s for k in PERIOD):
            out.append((line, "기간이 자료(PRD 14절: 2026-10-20 ~ 2026-11-02)와 다르다"))
        if s.startswith("|") and "문서화" in s and re.search(r"S3|S4", s):
            out.append((line, "문서화는 S1 · S2만이다(S3 · S4는 통역)"))
        if s.startswith("|") and "통역" in s and re.search(r"S1|S2", s) and "문서화" not in s:
            out.append((line, "통역은 S3 · S4만이다(S1 · S2는 문서화)"))
        bad = [n for n in re.findall(r"\d+(?:\.\d+)?\s?" + UNIT, s) if norm(n) not in norm(prd)]
        if bad:
            out.append((line, f"자료에 없는 숫자 {bad} — 자료에 있는 표현으로 바꾸거나 숫자를 뺀다"))
        if HAN.search(s):
            out.append((line, "한자 · 중국어 문장부호가 섞였다 — 한국어로 바꾼다"))
        if line in head and s.startswith("| A") and any(int(n) > 7 for n in re.findall(r"(\d+)절", s)):
            out.append((line, "가정 표의 «영향받는 곳»은 이 기획서의 절 번호(1 ~ 7절)로 쓴다"))
        if line in sec3 and "근거 없음" in s:
            out.append((line, "자료(PRD 2절)에 근거가 있다: 지식노동자 56%(C-03), 결정 공유 절차 확신 20%(C-04), 외부 근거 116건 묶음 등. 근거를 자료의 뜻 그대로 쓴다"))
        if line in section(body, 5) and re.search(r"로그인|비개발자 홈|개발자 홈", s):
            out.append((line, "자료에 없는 화면(로그인 · 직군별 홈)이다. 용어집의 «앱 화면»(대화 화면 · 직군 프리셋 · 카드 · 설정)으로 바꾼다"))
    for m in re.finditer(r"^## \d\.[^\n]*\n\s*\n?(\*\*[^\n]+\*\*)\s*$", body, flags=re.M):   # 굵은 결론 길이
        lead = m.group(1)
        if len(lead) > 104 or len(re.findall(r"다\.", lead)) > 1:
            out.append((lead, "굵은 결론은 한 문장, 100자 안쪽으로 줄인다"))
    seen, uniq = set(), []
    for l, why in out:
        if (l, why) not in seen:
            seen.add((l, why)); uniq.append((l, why))
    return uniq


def diagram_issues(doc, prd):
    """{블록 번호: 이유} — 도면 안의 용어 범위, 날짜가 있는데 날짜 없는 일정."""
    out = {}
    for i, m in enumerate(blocks(doc)):
        code = m.group(1)
        for lab in re.findall(r'"([^"]+)"|\[([^\]]+)\]', code):
            t = "".join(lab).strip()
            # 라벨이 용어를 «설명»할 때만 본다(«통역: …», «통역 → …»). 직원 이름을 늘어놓은 라벨은 제외
            defines = lambda term: t.startswith(term) or f"{term}:" in t or f"{term} →" in t
            if defines("통역") and re.search(r"이슈|회의|S1|S2", t):
                out[i] = "라벨의 용어 범위가 틀렸다: 통역은 진행 보고 · 사정 전달(S3 · S4)이다. 요청 → 이슈 · 회의는 문서화다"
            if defines("문서화") and re.search(r"진행|보고|요약|S3|S4", t):
                out[i] = "라벨의 용어 범위가 틀렸다: 문서화는 요청 → 이슈 · 회의 → 결정(S1 · S2)이다. 진행 보고는 통역이다"
            if re.search(r"[가-힣][A-Za-z]{2,}|[A-Za-z]{2,}[가-힣]{2,}", t) and not re.search(r"GitHub|PR|CI|AI|IA|SQLite|OpenAI|STT|TTS|Vision|LLM", t):
                out[i] = f"라벨에 한글과 영문이 섞인 오타가 있다: {t[:30]}"
            if re.search(r"로그인|비개발자 홈|개발자 홈", t):
                out[i] = "자료에 없는 화면(로그인 · 직군별 홈)을 그렸다. 용어집의 «앱 화면»만 쓴다"
        if code.lstrip().startswith("gantt") and "dateFormat X" in code and "2026-10-20" in prd:
            out[i] = "자료(PRD 14절)에 날짜가 있다: 2026-10-20 ~ 2026-11-02. 실제 날짜(dateFormat YYYY-MM-DD)로 그린다"
        if code.lstrip().startswith("gantt"):                 # 기간 밖으로 넘어가는 일정
            for d, dur in re.findall(r"(\d{4}-\d{2}-\d{2}),\s*(\d+)d", code):
                y, mo, dd = map(int, d.split("-"))
                end = (mo, dd + int(dur) - 1)
                if (mo, dd) < (10, 20) or end > (11, 2) and not (mo == 11 and dd == 2 and int(dur) <= 1):
                    out[i] = "일정이 프로젝트 기간(2026-10-20 ~ 11-02)을 벗어난다. 용어집의 «일정»(PRD 14절)대로 그린다"
                    break
    return out


def content_issues(doc):
    """(설명) — 줄 하나로 못 고치는 내용 문제. 점수에서 뺀다: 2절 범위 누락, 중복 문장, 지어낸 화면."""
    out = []
    body = re.sub(r"```mermaid.*?```", "", doc, flags=re.S)
    sec2, sec5 = section(body, 2), section(body, 5)
    # 2절 표에서 첫 칸이 통역 · 문서화인 행들을 합쳐, 각 키워드가 맡은 S 번호를 모두 담는지 본다(행을 기능마다 나눠 써도 된다)
    codes = {"통역": set(), "문서화": set()}
    for l in sec2.splitlines():
        cells = l.split("|")
        if l.startswith("|") and len(cells) > 3:
            for key in codes:
                if key in cells[1]:
                    codes[key] |= set(re.findall(r"S[1-4]", l))
    if codes["통역"] and not {"S3", "S4"} <= codes["통역"]:
        out.append("2절 통역 행들이 S3 · S4를 모두 담지 않는다")
    if codes["문서화"] and not {"S1", "S2"} <= codes["문서화"]:
        out.append("2절 문서화 행들이 S1 · S2를 모두 담지 않는다")
    leads = re.findall(r"^## \d\.[^\n]*\n\s*\n?(\*\*[^\n]+\*\*)", body, flags=re.M)
    if len(leads) != len(set(leads)):
        out.append("절 결론 문장이 다른 절과 같다")
    cells = [c.strip() for l in body.splitlines() if l.startswith("|") for c in l.split("|")[2:-1] if len(c.strip()) > 30]
    if len(cells) != len(set(cells)):
        out.append("표 칸 문장이 다른 행과 똑같다")
    if re.search(r"로그인|비개발자 홈|개발자 홈", sec5):
        out.append("5절에 자료에 없는 화면(로그인 · 직군별 홈)이 있다")
    return out


def stories_in(doc):
    return len(re.findall(r"로서 [^|\n]{0,100}(?:싶다|바란다|원한다)", section(doc, 2)))


def fix_line(system, prd, gloss, line, why):
    """고친 한 줄을 받되, 모양이 맞을 때만 쓴다. 아니면 None."""
    out, _ = chat(system, f"# 자료: PRD\n\n{prd}\n\n{gloss}\n\n기획서의 다음 한 줄에 문제가 있다: {why}\n\n줄: {line}\n\n"
                          "고친 한 줄만 출력한다. 문서 전체나 설명을 쓰지 않는다. 표 행이면 같은 열 수의 표 행 하나다.", 400)
    s = line.strip()
    for cand in (l for l in out.splitlines() if l.strip()):
        c = cand.strip()
        if c.startswith("#") or HAN.search(c):
            continue
        if s.startswith("|") and not (c.startswith("|") and c.count("|") == s.count("|")):
            continue
        if s.startswith("**") and not (c.startswith("**") and c.endswith("**")):
            continue
        if not s.startswith("|") and c.startswith("|"):
            continue
        return cand if line.startswith(" ") is False else line[:len(line) - len(line.lstrip())] + c
    return None


def fix_keyword_table(system, prd, gloss, doc, log):
    """2절 키워드 표가 S1 ~ S4를 용어집대로 다 담지 않으면 표만 다시 받는다. 열 수 · S 번호가 맞을 때만 바꾼다."""
    if not any("2절" in c and ("S1" in c or "S3" in c) for c in content_issues(doc)):
        return doc
    out, _ = chat(system, f"# 자료: PRD\n\n{prd}\n\n{gloss}\n\n«2. 핵심 기능» 절의 키워드 표를 다시 써라. 머리줄은 "
                          "| 키워드 | 입력 → 결과 | 무엇이 달라지나 | 이번 범위 | 이고, 구분줄 뒤 4행: 문서화(S1 요청 → 이슈), 문서화(S2 회의 → 결정 · 할 일), "
                          "통역(S3 진행 보고), 통역(S4 사정 전달 · 통역). 이번 범위 칸에는 S 번호와 «이번에 끝까지» 또는 «시간이 남으면»(PRD 11절)을 쓴다. 표만 출력한다.", 1500)
    rows = [l.strip() for l in out.splitlines() if l.strip().startswith("|") and l.strip().count("|") == 5 and not HAN.search(l)]
    got = set(re.findall(r"S[1-4]", "\n".join(rows)))
    if len(rows) < 6 or not re.match(r"\|\s*-", rows[1]) or got != {"S1", "S2", "S3", "S4"}:
        log["repairs"]["rejected"] += 1
        return doc
    head, sep, rest = doc.partition("\n## 2.")
    sec2, sep3, tail = rest.partition("\n## 3.")
    m = re.search(r"^\|[^\n]*키워드[^\n]*\n(?:\|[^\n]*\n?)+", sec2, flags=re.M)
    if not m:
        log["repairs"]["rejected"] += 1
        return doc
    sec2 = sec2[:m.start()] + "\n".join(rows) + "\n" + sec2[m.end():]
    log["repairs"]["keyword_table"] = log["repairs"].get("keyword_table", 0) + 1
    return head + sep + sec2 + sep3 + tail


def fix_block(system, code, why):
    out, _ = chat(system, f"다음 mermaid 도면을 고친다. 이유: {why}\n\n```mermaid\n{code}```\n\n"
                          "지시문의 도면 규칙과 틀대로 다시 써라. ```mermaid 블록 하나만 출력한다.", 3000)
    m = re.search(r"```mermaid\s*\n(.*?)```", out, flags=re.S)
    return m.group(1) if m else None


def one_candidate(system, source, prd, gloss):
    log = {"repairs": {"mermaid": 0, "lead": 0, "lines": 0, "stories": 0, "rejected": 0}}
    doc, model = chat(system, source, 9000)
    log["model"] = model
    for _ in range(2):                                          # 도면: 문법 오류 + 용어 · 날짜
        errs = {**{i: f"그려지지 않는다: {e[:300]}" for i, e in mermaid_errors(doc).items()}, **diagram_issues(doc, prd)}
        if not errs:
            break
        bs = blocks(doc)
        for i in sorted(errs, reverse=True):
            code = fix_block(system, bs[i].group(1), errs[i])
            if code:
                doc = doc[:bs[i].start()] + f"```mermaid\n{code}```" + doc[bs[i].end():]; log["repairs"]["mermaid"] += 1
    pieces = re.split(r"(^## .+$)", doc, flags=re.M)             # 두괄식: 결론이 없거나 다른 절과 같은 절에 굵은 한 줄
    seen_leads = set()
    for k, piece in enumerate(pieces):
        if piece.startswith("## ") and k + 1 < len(pieces):
            first = next((l for l in pieces[k + 1].splitlines() if l.strip()), "").strip()
            has_lead = first.startswith("**") and first.endswith("**")
            if has_lead and first not in seen_leads:
                seen_leads.add(first); continue
            body_k = pieces[k + 1].replace(first, "", 1) if has_lead else pieces[k + 1]
            out, _ = chat(None, f"아래는 기획서의 «{piece[3:]}» 절이다.\n\n{body_k[:3000]}\n\n이 절의 결론을 문어체(~다) 한 문장, 100자 안쪽으로 써라. "
                                "절 안에 있는 내용만 쓴다. 다른 절의 결론과 겹치지 않게 이 절만의 내용으로 쓴다. **굵게** 감싼 한 줄만 출력한다.", 300)
            cand = next((l.strip() for l in out.splitlines() if l.strip().startswith("**") and l.strip().endswith("**")), None)
            if cand and not HAN.search(cand) and cand not in seen_leads:
                pieces[k + 1] = "\n\n" + cand + "\n" + body_k.lstrip("\n"); seen_leads.add(cand); log["repairs"]["lead"] += 1
            else:
                log["repairs"]["rejected"] += 1
    doc = "".join(pieces)
    doc = fix_keyword_table(system, prd, gloss, doc, log)        # 2절 키워드 표: 통역 S3 · S4, 문서화 S1 · S2를 모두 담게
    if stories_in(doc) < 3:                                      # 스토리: 표 줄만 받는다
        out, _ = chat(system, f"# 자료: PRD\n\n{prd}\n\n{gloss}\n\n«2. 핵심 기능» 절에 넣을 사용자 스토리 표를 써라. "
                              "| 키워드 | 스토리 | 확인 기준 | 머리줄과 구분줄 뒤 3 ~ 5행. 키워드 칸은 «문서화» 또는 «통역»(용어집의 연결대로). "
                              "스토리는 «<누구>로서 <무엇>을 하고 싶다. 그래야 <왜>». 확인 기준은 PRD 12절에서. 표만 출력한다.", 1500)
        rows = [l.strip() for l in out.splitlines() if l.strip().startswith("|") and l.strip().count("|") == 4 and not HAN.search(l)]
        if len(rows) >= 5 and re.match(r"\|\s*-", rows[1]):
            table = "### 사용자 스토리\n\n" + "\n".join(rows)
            head, sep, rest = doc.partition("\n## 2.")
            sec2, sep3, tail = rest.partition("\n## 3.")
            sec2 = re.sub(r"(?:###\s*사용자 스토리|\*\*사용자 스토리\*\*)[^\n]*\n(?:[ \t]*\n)*(?:\|[^\n]*\n?)*", "", sec2)
            doc = head + sep + sec2.rstrip() + "\n\n" + table + "\n" + sep3 + tail; log["repairs"]["stories"] += 1
        else:
            log["repairs"]["rejected"] += 1
    issues = line_issues(doc, prd)                               # 줄 단위 사실 · 표현
    log["issues_before"] = [w[:50] for _, w in issues]
    for line, why in issues:
        fixed = fix_line(system, prd, gloss, line, why)
        if fixed and fixed.strip() != line.strip() and line in doc:
            doc = doc.replace(line, fixed, 1); log["repairs"]["lines"] += 1
        else:
            log["repairs"]["rejected"] += 1
    # 다시 잰다
    errs_final = len(mermaid_errors(doc)); diag_after = diagram_issues(doc, prd)
    struct = structure_issues(doc); issues_after = line_issues(doc, prd); stories = stories_in(doc)
    content = content_issues(doc)
    body = re.sub(r"```mermaid.*?```", "", doc, flags=re.S)
    parts = re.split(r"^## .+$", doc, flags=re.M)[1:]
    lead_ratio = sum(1 for p in parts if next((l for l in p.splitlines() if l.strip()), "").lstrip().startswith("**")) / max(len(parts), 1)
    n_diag = len(blocks(doc)) - errs_final
    score = (min(n_diag, 6) / 6 * 3 + min(stories, 5) / 5 * 3 + lead_ratio * 2 + (1 if 4500 <= len(body) <= 9000 else 0)
             - 5 * len(struct) - 2 * len(issues_after) - 2 * len(content) - len(diag_after) - errs_final)
    log.update({"mermaid_errors_final": errs_final, "diagram_issues": list(diag_after.values()), "structure": struct, "content": content,
                "issues_after": [w[:60] for _, w in issues_after], "diagrams_ok": n_diag, "stories": stories,
                "lead_ratio": round(lead_ratio, 2), "chars": len(body), "score": round(score, 2)})
    return doc, log


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    label, n = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 3
    prd = (PROJECT / "docs" / "PRD.md").read_text(encoding="utf-8")
    gloss = (HERE / "glossary.md").read_text(encoding="utf-8")
    system = ((HERE / "server_skill.md").read_text(encoding="utf-8") + "\n" + EXTRA_RULES + "\n" + gloss
              + "\n\n## 틀 예시 — 다른 주제의 기획서에서 내용 칸을 비운 것. 모양 · 분량 · 표 · 도면 · 사용자 스토리 수만 따른다. "
              "괄호 안 안내 문구와 이 예시의 내용은 가져오지 않는다\n\n" + (HERE / "example-template.md").read_text(encoding="utf-8"))
    source = f"# 자료 1: PRD\n\n{prd}\n\n# 자료 2\n\n{FEEDBACK}\n\n{ASK}"
    RUNS.mkdir(exist_ok=True)
    logs = []
    for k in range(1, n + 1):
        t0 = time.perf_counter(); c0 = STATS["calls"]
        doc, log = one_candidate(system, source, prd, gloss)
        log["sec"] = round(time.perf_counter() - t0, 1); log["calls"] = STATS["calls"] - c0
        (RUNS / f"기획서-{label}-step3-c{k}.md").write_text(doc.strip() + "\n", encoding="utf-8", newline="\n")
        logs.append(log)
        print(f"c{k}: 점수 {log['score']} · {log['sec']}초 · 호출 {log['calls']} · 도면 {log['diagrams_ok']} · 스토리 {log['stories']} · "
              f"글자 {log['chars']} · 보정 {log['repairs']} · 구조 {log['structure']} · 내용 {log['content']} · 남은 줄 문제 {log['issues_after']} · 도면 문제 {log['diagram_issues']}")
    best = max(range(n), key=lambda i: logs[i]["score"])
    (HERE.parent / f"기획서-{label}-step3-best.md").write_text(
        (RUNS / f"기획서-{label}-step3-c{best + 1}.md").read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    (HERE / f"agency4-{label}.json").write_text(json.dumps({"best": best + 1, "candidates": logs, "total": STATS},
                                                           ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(f"고른 판: c{best + 1}")
