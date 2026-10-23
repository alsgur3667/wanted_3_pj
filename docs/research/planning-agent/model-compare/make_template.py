"""예시 기획서(example-pt-gym.md)에서 «내용이 옮겨 가기 쉬운 칸»을 비워 틀 예시(example-template.md)를 만든다.
가정 · 정할 것 칸과 한 장 요약의 기간 칸, 일정 도면 제목이 다른 기획서로 그대로 옮겨진 일(3차 시험)을 막으려는 것이다."""
import re
from pathlib import Path

HERE = Path(__file__).parent
t = (HERE / "example-pt-gym.md").read_text(encoding="utf-8")
t = re.sub(r"^\| A(\d+) \|[^\n]*$", lambda m: f"| A{m.group(1)} | (자료에 없어서 가정한 것만 적는다) | (영향받는 절) |", t, flags=re.M)
t = re.sub(r"^\| D(\d+) \|[^\n]*$", lambda m: f"| D{m.group(1)} | (자료에서 아직 정하지 않은 것. 답은 쓰지 않는다) | (정할 곳) |", t, flags=re.M)
t = re.sub(r"^\| 기간 \|[^\n]*$", "| 기간 | (자료에 있는 기간을 그대로. 없을 때만 «정할 것») |", t, flags=re.M)
t = t.replace("title 순서만 보이는 일정(칸 길이는 실제 기간이 아니다)", "title 일정(자료에 날짜가 있으면 그 날짜로)")
# 4차 시험에서 옮겨 간 문장들: «근거 없음», «날짜는 정할 것(Dn) · 순서만», 본문 속 «(Dn에서 확정)» 같은 번호 참조
t = re.sub(r"^- \*\*문제의 근거: 근거 없음\.\*\*[^\n]*$", "- **문제의 근거**: (자료에 있는 근거를 출처와 함께. 자료에 근거가 없을 때만 «근거 없음»과 모을 근거)", t, flags=re.M)
t = re.sub(r"^\*\*일정\*\* — [^\n]*$", "**일정** — (자료에 날짜가 있으면 그 날짜로 그린다. 없을 때만 순서만 보이고 정할 것으로 보낸다)", t, flags=re.M)
t = re.sub(r"\(D\d+[^)]*\)", "", t)
(HERE / "example-template.md").write_text(t, encoding="utf-8", newline="\n")
print("틀 예시 작성:", len(t), "자")
