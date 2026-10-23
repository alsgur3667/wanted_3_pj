"""세 작성자(claude · qwen3-vl-8b · qwen3-14b)의 기획서를 같은 기준으로 잰다. 로컬 전용."""
import json, re, subprocess, sys
from pathlib import Path
sys.stdout.reconfigure(encoding="utf-8")
HERE = Path(__file__).parent
CHECK = Path.home() / ".claude/skills/planning-doc/check_mermaid.py"
rows = []
for who in ["claude", "qwen3-vl-8b", "qwen3-14b"]:
    for idea in ["meeting-room", "pt-gym"]:
        f = HERE / who / f"{idea}.md"; t = f.read_text(encoding="utf-8")
        body = re.sub(r"```mermaid.*?```", "", t, flags=re.S)
        secs = re.findall(r"^## (\d)\.", t, flags=re.M)
        # 두괄식: 절 제목 다음 첫 글 줄이 굵게 시작하는가
        heads = re.split(r"^## \d\..*$", t, flags=re.M)[1:]
        bold = sum(1 for h in heads if (next((l for l in h.splitlines() if l.strip()), "").strip().startswith("**")))
        nums = [m for m in re.findall(r"(?<![A-Za-zㄱ-힣#\-])\d+(?:[.,]\d+)?\s?(?:%|분|초|명|원|개|회|시간|일|주|개월|건|배|만)", body)]
        out = subprocess.run(["uv", "run", "--no-project", "--with", "playwright", "python", str(CHECK), str(f)], capture_output=True, text=True, encoding="utf-8")
        m = re.search(r"(\d+)개 중 오류 (\d+)개", out.stdout)
        rows.append({"작성": who, "아이디어": idea, "글자": len(body), "절": len(set(secs)), "두괄식": f"{bold}/{len(heads)}",
                     "도면": f"{int(m.group(1)) - int(m.group(2))}/{m.group(1)}" if m else "0/0",
                     "스토리": len(re.findall(r"로서 .{0,60}(?:싶다|바란다|원한다)", body)),
                     "위험표": "위험" in body and "대응" in body, "역할검토": "역할" in body and ("반대" in body or "개발" in body),
                     "확인필요": body.count("확인 필요"), "목표값미정": body.count("목표값 미정") + body.count("미정"),
                     "숫자+단위": len(nums), "숫자예": nums[:6]})
for r in rows: print(json.dumps(r, ensure_ascii=False))
(HERE / "score.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
