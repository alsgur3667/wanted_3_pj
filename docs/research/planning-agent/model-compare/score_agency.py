"""AI Agency 기획서 8판을 같은 기준으로 잰다(로컬 전용). 결과: score_agency.json + 표 출력."""
import json, re, subprocess, sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
LAB = Path(__file__).parents[1]
PRD = (LAB.parents[1] / "docs" / "PRD.md").read_text(encoding="utf-8")
CHECK = Path.home() / ".claude/skills/planning-doc/check_mermaid.py"
METRICS = Path.home() / ".claude/skills/humanize-korean/references/metrics_v2.py"
VERSIONS = [("Claude · Skill(원본)", "기획서-원본.md"), ("Claude · Skill v2", "기획서-planning-doc-v2.md"),
            ("Claude · fluent-korean", "기획서-fluent-korean.md"), ("Claude · im-not-ai", "기획서-im-not-ai.md"),
            ("VL-8B · Skill 없음", "기획서-qwen3-vl-8b-no-skill.md"), ("VL-8B · Skill", "기획서-qwen3-vl-8b-skill.md"),
            ("14B · Skill 없음", "기획서-qwen3-14b-no-skill.md"), ("14B · Skill", "기획서-qwen3-14b-skill.md"),
            ("VL-8B · 서버용 Skill+검사", "기획서-qwen3-vl-8b-skill2.md"), ("14B · 서버용 Skill+검사", "기획서-qwen3-14b-skill2.md"),
            ("14B 추론 · 서버용 Skill+검사", "기획서-qwen3-14b-think-skill2.md"), ("30B-A3B · 서버용 Skill+검사", "기획서-qwen3-30b-a3b-skill2.md"),
            ("30B-A3B · 1단계 A", "기획서-qwen3-30b-a3b-step1a-skill2.md"), ("30B-A3B · 1단계 B", "기획서-qwen3-30b-a3b-step1b-skill2.md"),
            ("30B-A3B · 2단계 고른 판", "기획서-qwen3-30b-a3b-step2-best.md")]
SKILL_SECTIONS = ["한 장 요약", "핵심 기능", "배경", "사용 장면", "정보 구조", "개발 계획", "정할 것"]
UNIT = r"(?:%|GB|MB|초|분|명|원|개|회|시간|일|주|건|배|토큰)"


def norm(x):
    return re.sub(r"\s", "", x)


rows = []
for name, fn in VERSIONS:
    src = LAB / fn if (LAB / fn).exists() else LAB / "server-runs" / fn
    t = src.read_text(encoding="utf-8")
    body = re.sub(r"```mermaid.*?```", "", t, flags=re.S)
    h2 = re.findall(r"^## (.+)$", t, flags=re.M)
    parts = re.split(r"^## .+$", t, flags=re.M)[1:]
    lead = sum(1 for p in parts if next((l for l in p.splitlines() if l.strip()), "").lstrip().startswith("**"))
    one = next((l for l in t.splitlines() if l.startswith(">")), "")
    nums = set(re.findall(r"\d+(?:\.\d+)?\s?" + UNIT, body))
    invented = sorted(n for n in nums if norm(n) not in norm(PRD))
    reqs = {int(r) for r in re.findall(r"REQ-(\d+)", body)}
    bad_req = sorted(r for r in reqs if r > 21)
    out = subprocess.run(["uv", "run", "--no-project", "--with", "playwright", "python", str(CHECK), str(src)],
                         capture_output=True, text=True, encoding="utf-8").stdout
    m = re.search(r"(\d+)개 중 오류 (\d+)개", out)
    diag = f"{int(m.group(1)) - int(m.group(2))}/{m.group(1)}" if m else "0/0"
    mj = Path(__import__("tempfile").gettempdir()) / f"metrics-{fn}.json"
    subprocess.run([sys.executable, str(METRICS), "--input", str(src), "--genre", "essay", "--output", str(mj)], capture_output=True)
    md = json.loads(mj.read_text(encoding="utf-8")) if mj.exists() else {}
    rows.append({
        "판": name, "글자": len(body), "절(##)": len(h2),
        "Skill 7절": sum(any(s in h for h in h2) for s in SKILL_SECTIONS),
        "두괄식": f"{lead}/{len(parts)}", "한 줄에 문제": any(k in one for k in ("문제", "줄이", "흩어", "누락", "빠지")),
        "통역·문서화": ("통역" in body) and ("문서화" in body), "도면": diag,
        "스토리": len(re.findall(r"로서 [^|\n]{0,80}(?:싶다|바란다|원한다)", body)),
        "키워드 연결 오류": [l.strip()[:60] for l in body.splitlines() if l.startswith("|") and "통역" in l and "이슈" in l and not any(k in l for k in ("보고", "설명", "사정", "진행"))],
        "정할것 칸 채움": bool(re.search(r"\| *D\d+[^\n]*\d+ ?(?:분|초|%|회|일)", body)),
        "위험표": bool(re.search(r"위험.{0,10}\|.{0,20}대응|위험과 대응", body)), "IA": "정보 구조" in t or "IA" in t,
        "PRD에 없는 숫자": invented, "없는 REQ": bad_req,
        # 사실 검사: 기간 시작일(PRD: 2026-10-20), 문서화 범위(S1 · S2만)
        "기간 오류": bool(re.search(r"기간[^\n]{0,20}2026[-./]10[-./]2[1-9]", body)) or ("10-20" not in body and "10/20" not in body and "10월 20" not in body),
        "문서화 범위 오류": any("문서화" in l and re.search(r"S3|S4", l) for l in body.splitlines() if l.startswith("|")),
        "도면 수": len(re.findall(r"```mermaid", t)),
        "AI티 위험": md.get("risk_score"), "연결어미 쉼표": round(md.get("metrics", {}).get("ending_comma_rate", 0), 3),
    })
for r in rows:
    print(json.dumps(r, ensure_ascii=False))
(Path(__file__).parent / "score_agency.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
