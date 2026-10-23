"""AI Agency 기획서를 서버 모델로 «Skill 없이» · «planning-doc Skill 적용» 두 번 쓰게 한다(로컬 전용 시험).

    python agency.py <라벨>     예: python agency.py qwen3-vl-8b
결과: ../기획서-<라벨>-no-skill.md, ../기획서-<라벨>-skill.md, agency-<라벨>.json
입력은 두 경우 모두 같다: docs/PRD.md 전체 + 10/21 강사 피드백 요점. 차이는 Skill 본문을 지시로 주느냐뿐이다.
"""
import json, re, sys, time, urllib.request
from pathlib import Path

HERE = Path(__file__).parent
PROJECT = HERE.parents[2]
API = "http://127.0.0.1:8210/v1"

FEEDBACK = """10/21 강사 피드백 요점:
- 한 줄 소개에 «어떤 문제를 해결하려고 만드는지»를 넣는다
- 핵심 기능은 긴 설명보다 «통역 · 문서화» 두 키워드로 먼저 제시한다
- 모든 설명은 두괄식 · 키워드 중심으로 쓴다. 권장 구성: 표지 → 핵심 기능 → 배경 → 개발 계획"""

ASK = ("위 자료(PRD와 강사 피드백)로 «AI Agency» 기획서를 Markdown으로 써라. 저장소 문서라 문어체(~다)로 쓴다. "
       "사용자에게 되물을 수 없으므로 필요한 가정은 직접 적고 진행한다. 기준일은 2026-10-22.")


def chat(system, user, max_tokens=6000):
    model = json.loads(urllib.request.urlopen(API + "/models", timeout=30).read())["data"][0]["id"]
    msgs = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": user}]
    body = {"model": model, "messages": msgs, "temperature": 0.3, "max_tokens": max_tokens,
            "chat_template_kwargs": {"enable_thinking": False}}
    t = time.perf_counter()
    req = urllib.request.Request(API + "/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
    j = json.loads(urllib.request.urlopen(req, timeout=1200).read())
    text = re.sub(r"<think>.*?</think>", "", j["choices"][0]["message"]["content"] or "", flags=re.S).strip()
    text = re.sub(r"^```(?:markdown|md)?\s*\n(.*)\n```\s*$", r"\1", text, flags=re.S)   # 통째로 코드 블록에 싼 경우 벗긴다
    return text, round(time.perf_counter() - t, 1), j["usage"], j["choices"][0]["finish_reason"], model


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    label = sys.argv[1]
    prd = (PROJECT / "docs" / "PRD.md").read_text(encoding="utf-8")
    skill = (Path.home() / ".claude/skills/planning-doc/SKILL.md").read_text(encoding="utf-8")
    skill = re.sub(r"^---.*?---\s*", "", skill, flags=re.S)
    skill += "\n\n(이번 실행에서는 사용자에게 물을 수 없고 도면 검사 스크립트를 돌릴 수 없다. 가정 표로 진행하고, mermaid 문법은 위 규칙을 지켜 직접 조심한다.)"
    source = f"# 자료 1: PRD\n\n{prd}\n\n# 자료 2\n\n{FEEDBACK}\n\n{ASK}"
    log = {}
    for kind, system in [("no-skill", None), ("skill", skill)]:
        text, sec, usage, finish, model = chat(system, source)
        (HERE.parent / "server-runs" / f"기획서-{label}-{kind}.md").write_text(text + "\n", encoding="utf-8", newline="\n")
        log[kind] = {"model": model, "sec": sec, "prompt_tokens": usage["prompt_tokens"],
                     "completion_tokens": usage["completion_tokens"], "finish": finish}
        print(f"{kind}: {sec}초 · 입력 {usage['prompt_tokens']} · 출력 {usage['completion_tokens']}토큰 · {finish}")
    (HERE / f"agency-{label}.json").write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
