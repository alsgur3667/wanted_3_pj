"""서버 모델용으로 추린 Skill(server_skill.md)로 AI Agency 기획서를 쓰고, 도면 · 두괄식을 검사해 틀린 곳만 다시 쓰게 한다.

    python agency2.py <라벨> [--think]
결과: ../기획서-<라벨>-skill2.md, agency2-<라벨>.json (다시 쓰기 전 초안은 drafts/ 에)
"""
import json, re, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

HERE = Path(__file__).parent
PROJECT = HERE.parents[2]
API = "http://127.0.0.1:8210/v1"
CHECK = Path.home() / ".claude/skills/planning-doc/check_mermaid.py"
THINK = "--think" in sys.argv
REC = "--rec" in sys.argv          # 모델 카드 권장 생성 설정(Temperature 0.7 · TopP 0.8 · TopK 20 · MinP 0)
GLOSS = "--glossary" in sys.argv   # 용어집(glossary.md)을 지시에 더한다
EXAMPLE = "--example" in sys.argv  # 다른 주제의 좋은 기획서 한 편(example-pt-gym.md)을 예시로 준다
SUFFIX = next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--suffix=")), "")

FEEDBACK = """10/21 강사 피드백 요점:
- 한 줄 소개에 «어떤 문제를 해결하려고 만드는지»를 넣는다
- 핵심 기능은 긴 설명보다 «통역 · 문서화» 두 키워드로 먼저 제시한다
- 모든 설명은 두괄식 · 키워드 중심으로 쓴다. 권장 구성: 표지 → 핵심 기능 → 배경 → 개발 계획"""
ASK = ("위 자료(PRD와 강사 피드백)로 «AI Agency» 기획서를 써라. 사용자에게 되물을 수 없으므로 자료에 없는 것은 가정 표에 적고 진행한다. "
       "기준일은 2026-10-22, 근거는 «PRD 10/21판 · 10/21 강사 피드백».")
STATS = {"calls": 0, "sec": 0.0, "completion_tokens": 0}


def chat(system, user, max_tokens):
    model = json.loads(urllib.request.urlopen(API + "/models", timeout=30).read())["data"][0]["id"]
    body = {"model": model, "temperature": 0.7 if REC else (0.6 if THINK else 0.3), "max_tokens": max_tokens,
            "messages": ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": user}],
            "chat_template_kwargs": {"enable_thinking": THINK}}
    if REC:
        body.update({"top_p": 0.8, "top_k": 20, "min_p": 0})
    t = time.perf_counter()
    req = urllib.request.Request(API + "/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
    j = json.loads(urllib.request.urlopen(req, timeout=1800).read())
    STATS["calls"] += 1; STATS["sec"] += time.perf_counter() - t; STATS["completion_tokens"] += j["usage"]["completion_tokens"]
    msg = j["choices"][0]["message"]
    text = re.sub(r"<think>.*?</think>", "", msg.get("content") or "", flags=re.S).strip()
    text = re.sub(r"^```(?:markdown|md)?\s*\n(.*)\n```\s*$", r"\1", text, flags=re.S)
    return text, model, j["choices"][0]["finish_reason"]


def mermaid_errors(doc: str) -> dict[int, str]:
    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
        f.write(doc)
    out = subprocess.run(["uv", "run", "--no-project", "--with", "playwright", "python", str(CHECK), f.name],
                         capture_output=True, text=True, encoding="utf-8").stdout
    return {int(m.group(1)) - 1: m.group(2) for m in re.finditer(r"도면 (\d+) \([^)]*\): 오류 — (.*)", out)}


def blocks(doc):
    return list(re.finditer(r"```mermaid\s*\n(.*?)```", doc, flags=re.S))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    label = sys.argv[1] + ("-think" if THINK else "") + SUFFIX
    skill = (HERE / "server_skill.md").read_text(encoding="utf-8")
    if GLOSS:
        skill += "\n\n" + (HERE / "glossary.md").read_text(encoding="utf-8")
    if EXAMPLE:
        skill += ("\n\n## 예시 — 다른 주제로 잘 쓴 기획서 한 편. 분량 · 두괄식 · 표 · 도면 · 사용자 스토리 수를 이만큼 쓴다. 내용은 가져오지 않는다\n\n"
                  + (HERE / "example-pt-gym.md").read_text(encoding="utf-8"))
    prd = (PROJECT / "docs" / "PRD.md").read_text(encoding="utf-8")
    source = f"# 자료 1: PRD\n\n{prd}\n\n# 자료 2\n\n{FEEDBACK}\n\n{ASK}"
    doc, model, finish = chat(skill, source, 16000 if THINK else 6000)
    (HERE / "drafts").mkdir(exist_ok=True)
    (HERE / "drafts" / f"{label}.md").write_text(doc, encoding="utf-8")
    log = {"model": model, "think": THINK, "rec": REC, "glossary": GLOSS, "example": EXAMPLE, "first_finish": finish, "repairs": {"mermaid": 0, "lead": 0}}

    # 1) 도면: 오류 난 블록만 오류 메시지와 함께 다시 쓰게 한다(최대 2바퀴)
    for _ in range(2):
        errs = mermaid_errors(doc)
        log.setdefault("mermaid_errors_per_round", []).append(len(errs))
        if not errs:
            break
        bs = blocks(doc)
        for i in sorted(errs, reverse=True):
            fixed, _, _ = chat(skill, f"다음 mermaid 도면이 그려지지 않는다. 오류: {errs[i][:400]}\n\n```mermaid\n{bs[i].group(1)}```\n\n"
                                      "같은 내용을 지시문의 도면 규칙과 틀대로 다시 써라. ```mermaid 블록 하나만 출력한다.", 3000 if not THINK else 8000)
            m = re.search(r"```mermaid\s*\n(.*?)```", fixed, flags=re.S)
            if m:
                doc = doc[:bs[i].start()] + f"```mermaid\n{m.group(1)}```" + doc[bs[i].end():]
                log["repairs"]["mermaid"] += 1
    log["mermaid_errors_final"] = len(mermaid_errors(doc))

    # 2) 두괄식: 첫 줄이 굵은 결론이 아닌 ## 절에 결론 한 문장을 받아 넣는다
    out_parts, pieces = [], re.split(r"(^## .+$)", doc, flags=re.M)
    for k, piece in enumerate(pieces):
        out_parts.append(piece)
        if piece.startswith("## ") and k + 1 < len(pieces):
            nxt = pieces[k + 1]
            first = next((l for l in nxt.splitlines() if l.strip()), "")
            if not first.lstrip().startswith("**"):
                lead, _, _ = chat(None, f"아래는 기획서의 «{piece[3:]}» 절이다.\n\n{nxt[:3000]}\n\n이 절의 결론을 문어체(~다) 한 문장으로 써라. "
                                        "절 안에 있는 내용만 쓴다. **굵게** 감싼 한 줄만 출력한다.", 300 if not THINK else 3000)
                lead = lead.strip().splitlines()[0] if lead.strip() else ""
                if lead:
                    if not lead.startswith("**"):
                        lead = f"**{lead.strip('* ')}**"
                    pieces[k + 1] = "\n\n" + lead + "\n" + nxt
                    log["repairs"]["lead"] += 1
    doc = "".join(pieces)

    (HERE.parent / "server-runs" / f"기획서-{label}-skill2.md").write_text(doc.strip() + "\n", encoding="utf-8", newline="\n")
    log.update({k: round(v, 1) if isinstance(v, float) else v for k, v in STATS.items()})
    (HERE / f"agency2-{label}.json").write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(log, ensure_ascii=False))
