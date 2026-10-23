"""30B-A3B 발전 2단계: 틀 예시 + 사실 검사 루프 + 세 판 써서 고르기(best-of-N). 로컬 전용 시험.

    python agency3.py <라벨> [N]      예: python agency3.py qwen3-30b-a3b 3
결과: ../기획서-<라벨>-step2-c1..cN.md, ../기획서-<라벨>-step2-best.md, agency3-<라벨>.json

한 판마다: 쓰기 → 도면 검사 · 다시 쓰기(최대 2바퀴) → 두괄식 보정 → 사실 검사 · 줄 단위 다시 쓰기(1바퀴) → 다시 검사 → 점수.
사실 검사 기준은 PRD와 용어집에 있는 것만 쓴다(기간 시작일, 문서화 · 통역 범위).
"""
import json, re, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

HERE = Path(__file__).parent
PROJECT = HERE.parents[2]
API = "http://127.0.0.1:8210/v1"
CHECK = Path.home() / ".claude/skills/planning-doc/check_mermaid.py"
UNIT = r"(?:%|GB|MB|초|분|명|원|개|회|시간|일|주|건|배|토큰)"
FACTS = {"period_start": ("10-20", "10/20", "10월 20"), "doc": ("S1", "S2"), "interp": ("S3", "S4")}
FEEDBACK = """10/21 강사 피드백 요점:
- 한 줄 소개에 «어떤 문제를 해결하려고 만드는지»를 넣는다
- 핵심 기능은 긴 설명보다 «통역 · 문서화» 두 키워드로 먼저 제시한다
- 모든 설명은 두괄식 · 키워드 중심으로 쓴다. 권장 구성: 표지 → 핵심 기능 → 배경 → 개발 계획"""
ASK = ("위 자료(PRD와 강사 피드백)로 «AI Agency» 기획서를 써라. 사용자에게 되물을 수 없으므로 자료에 없는 것만 가정 표에 적고 진행한다. "
       "기준일은 2026-10-22, 근거는 «PRD 10/21판 · 10/21 강사 피드백».")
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


def fact_issues(doc, prd):
    """(줄, 문제 설명) 목록과 사용자 스토리 개수. 도면 안은 보지 않는다."""
    body = re.sub(r"```mermaid.*?```", "", doc, flags=re.S)
    issues = []
    norm = lambda x: re.sub(r"\s", "", x)
    sec1 = body.split("## 1.", 1)[1].split("\n## ", 1)[0] if "## 1." in body else ""
    for line in body.splitlines():
        s = line.strip()
        if not s:
            continue
        # 기간: 1절 한 장 요약 표의 «기간» 행만 본다(일정 표 머리줄은 제외)
        if line in sec1 and re.match(r"\|\s*기간[^|]*\|", s) and not any(k in s for k in FACTS["period_start"]):
            issues.append((line, "기간이 자료(PRD 14절: 2026-10-20 ~ 2026-11-02)와 다르다"))
        if s.startswith("|") and "문서화" in s and any(k in s for k in FACTS["interp"]):
            issues.append((line, "문서화는 S1 · S2만이다(S3 · S4는 통역)"))
        if s.startswith("|") and "통역" in s and any(k in s for k in FACTS["doc"]) and "문서화" not in s:
            issues.append((line, "통역은 S3 · S4만이다(S1 · S2는 문서화)"))
        bad = [n for n in re.findall(r"\d+(?:\.\d+)?\s?" + UNIT, s) if norm(n) not in norm(prd)]
        if bad and not s.startswith("#"):
            issues.append((line, f"자료에 없는 숫자 {bad} — 자료에 있는 표현으로 바꾸거나 숫자를 뺀다"))
    # 사용자 스토리: 제목 모양(### · 굵게)과 상관없이 2절 안의 «~로서 … 싶다» 행을 센다
    sec2 = body.split("## 2.", 1)[1].split("\n## ", 1)[0] if "## 2." in body else ""
    stories = len(re.findall(r"로서 [^|\n]{0,100}(?:싶다|바란다|원한다)", sec2))
    seen, uniq = set(), []
    for l, why in issues:
        if l not in seen:
            seen.add(l); uniq.append((l, why))
    return uniq, stories


def blocks(doc):
    return list(re.finditer(r"```mermaid\s*\n(.*?)```", doc, flags=re.S))


def one_candidate(system, source, prd, gloss):
    log = {"repairs": {"mermaid": 0, "lead": 0, "fact_lines": 0, "stories": 0}}
    doc, model = chat(system, source, 9000)
    log["model"] = model
    for _ in range(2):                                     # 도면
        errs = mermaid_errors(doc)
        if not errs:
            break
        bs = blocks(doc)
        for i in sorted(errs, reverse=True):
            fixed, _ = chat(system, f"다음 mermaid 도면이 그려지지 않는다. 오류: {errs[i][:400]}\n\n```mermaid\n{bs[i].group(1)}```\n\n"
                                    "같은 내용을 지시문의 도면 규칙과 틀대로 다시 써라. ```mermaid 블록 하나만 출력한다.", 3000)
            m = re.search(r"```mermaid\s*\n(.*?)```", fixed, flags=re.S)
            if m:
                doc = doc[:bs[i].start()] + f"```mermaid\n{m.group(1)}```" + doc[bs[i].end():]; log["repairs"]["mermaid"] += 1
    pieces = re.split(r"(^## .+$)", doc, flags=re.M)        # 두괄식
    for k, piece in enumerate(pieces):
        if piece.startswith("## ") and k + 1 < len(pieces):
            first = next((l for l in pieces[k + 1].splitlines() if l.strip()), "")
            if not first.lstrip().startswith("**"):
                lead, _ = chat(None, f"아래는 기획서의 «{piece[3:]}» 절이다.\n\n{pieces[k + 1][:3000]}\n\n이 절의 결론을 문어체(~다) 한 문장으로 써라. "
                                     "절 안에 있는 내용만 쓴다. **굵게** 감싼 한 줄만 출력한다.", 300)
                lead = (lead.strip().splitlines() or [""])[0]
                if lead:
                    lead = lead if lead.startswith("**") else f"**{lead.strip('* ')}**"
                    pieces[k + 1] = "\n\n" + lead + "\n" + pieces[k + 1]; log["repairs"]["lead"] += 1
    doc = "".join(pieces)
    _, stories = fact_issues(doc, prd)                      # 스토리 먼저(새로 넣은 표도 아래 사실 검사를 받게)
    if stories < 3:
        table, _ = chat(system, f"# 자료: PRD\n\n{prd}\n\n{gloss}\n\n기획서 «2. 핵심 기능» 절에 넣을 «### 사용자 스토리» 표를 써라. "
                                "| 키워드 | 스토리 | 확인 기준 | 3 ~ 5행. 키워드 칸은 «문서화» 또는 «통역»만 쓴다(용어집의 연결대로). "
                                "스토리는 «<누구>로서 <무엇>을 하고 싶다. 그래야 <왜>», 확인 기준은 PRD 12절에서. "
                                "«### 사용자 스토리» 제목과 표만 출력한다.", 1500)
        if "|" in table:
            # 모델이 덧붙인 «## …» 절 제목 줄은 버린다(2절 제목이 두 번 생긴 일이 있었다)
            table = "\n".join(l for l in table.splitlines() if not re.match(r"\s*##\s", l) or l.strip().startswith("### ")).strip()
            if not table.startswith("### 사용자 스토리"):
                table = "### 사용자 스토리\n\n" + table
            # 2절 안의 기존 스토리 묶음(### 제목이든 굵은 글씨 제목이든, 이어지는 표까지)을 모두 지우고 새 표를 2절 끝에 넣는다
            head, sep, rest = doc.partition("\n## 2.")
            sec2, sep3, tail = rest.partition("\n## 3.")
            sec2 = re.sub(r"(?:###\s*사용자 스토리|\*\*사용자 스토리\*\*)[^\n]*\n(?:[ \t]*\n)*(?:\|[^\n]*\n?)*", "", sec2)
            doc = head + sep + sec2.rstrip() + "\n\n" + table + "\n" + sep3 + tail
            log["repairs"]["stories"] += 1
    issues, _ = fact_issues(doc, prd)                       # 사실: 틀린 줄만 다시 쓴다
    log["issues_before"] = [w for _, w in issues]
    for line, why in issues:
        fixed, _ = chat(system, f"# 자료: PRD\n\n{prd}\n\n{gloss}\n\n기획서의 다음 한 줄에 문제가 있다: {why}\n\n줄: {line}\n\n"
                                "같은 형식(표 행이면 같은 열 수)으로 고친 한 줄만 출력한다. 설명하지 않는다.", 400)
        fixed = next((l for l in fixed.splitlines() if l.strip()), "")
        if fixed and fixed.strip() != line.strip() and line in doc:
            doc = doc.replace(line, fixed, 1); log["repairs"]["fact_lines"] += 1
    # 다시 잰다
    errs_final = len(mermaid_errors(doc))
    issues_after, stories_after = fact_issues(doc, prd)
    body = re.sub(r"```mermaid.*?```", "", doc, flags=re.S)
    parts = re.split(r"^## .+$", doc, flags=re.M)[1:]
    lead_ratio = sum(1 for p in parts if next((l for l in p.splitlines() if l.strip()), "").lstrip().startswith("**")) / max(len(parts), 1)
    n_diag = len(blocks(doc)) - errs_final
    score = (min(n_diag, 6) / 6 * 3 + min(stories_after, 5) / 5 * 3 + lead_ratio * 2
             + (1 if 4500 <= len(body) <= 9000 else 0) - 2 * len(issues_after) - errs_final)
    log.update({"mermaid_errors_final": errs_final, "diagrams_ok": n_diag, "stories": stories_after, "lead_ratio": round(lead_ratio, 2),
                "chars": len(body), "issues_after": [w for _, w in issues_after], "score": round(score, 2)})
    return doc, log


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    label, n = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 3
    prd = (PROJECT / "docs" / "PRD.md").read_text(encoding="utf-8")
    gloss = (HERE / "glossary.md").read_text(encoding="utf-8")
    system = ((HERE / "server_skill.md").read_text(encoding="utf-8") + "\n\n" + gloss
              + "\n\n## 틀 예시 — 다른 주제의 기획서에서 내용 칸을 비운 것. 모양 · 분량 · 표 · 도면 · 사용자 스토리 수만 따른다. "
              "괄호 안 안내 문구와 이 예시의 내용은 가져오지 않는다\n\n" + (HERE / "example-template.md").read_text(encoding="utf-8"))
    source = f"# 자료 1: PRD\n\n{prd}\n\n# 자료 2\n\n{FEEDBACK}\n\n{ASK}"
    logs = []
    for k in range(1, n + 1):
        t0 = time.perf_counter(); before = dict(STATS)
        doc, log = one_candidate(system, source, prd, gloss)
        log["sec"] = round(time.perf_counter() - t0, 1); log["calls"] = STATS["calls"] - before["calls"]
        (HERE.parent / "server-runs" / f"기획서-{label}-step2-c{k}.md").write_text(doc.strip() + "\n", encoding="utf-8", newline="\n")
        logs.append(log)
        print(f"c{k}: 점수 {log['score']} · {log['sec']}초 · 호출 {log['calls']} · 도면 {log['diagrams_ok']} · 스토리 {log['stories']} · "
              f"글자 {log['chars']} · 보정 {log['repairs']} · 남은 문제 {log['issues_after']}")
    best = max(range(n), key=lambda i: logs[i]["score"])
    (HERE.parent / f"기획서-{label}-step2-best.md").write_text(
        (HERE.parent / "server-runs" / f"기획서-{label}-step2-c{best + 1}.md").read_text(encoding="utf-8"), encoding="utf-8", newline="\n")
    (HERE / f"agency3-{label}.json").write_text(json.dumps({"best": best + 1, "candidates": logs, "total": STATS},
                                                           ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(f"고른 판: c{best + 1}")
