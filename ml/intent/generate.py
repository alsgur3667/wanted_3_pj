"""다른 말투의 문장을 이 PC의 로컬 모델(Ollama)로 만든다. 손으로 쓴 데이터(train.tsv)만으로는 쓴 사람 말투에 맞춰지기 때문.

    python ml/intent/generate.py                 의도마다 문장을 만들어 data/generated.tsv 로
    python ml/intent/generate.py --model qwen3.5:4b --per-intent 60

만든 문장은 시나리오와 거의 같으면 버리고(train.py 와 같은 기준), 70%는 학습(gen_train.tsv) · 30%는 시험(gen_test.tsv)으로 나눈다.
"""
from __future__ import annotations

import argparse
import json
import random
import re
import urllib.error
import urllib.request

from train import HERE, INTENTS, read_scenarios, read_tsv, similar

DESC = {
    "request": "버그 신고, 기능 추가 요청, 디자인 수정 요청. 이슈로 남겨 달라는 말 포함",
    "status": "진행 상황 질문: 언제 되나, 누가 맡았나, 리뷰 대기 PR, 열린 이슈 목록",
    "change": "이미 정한 결정 · 범위 · 일정을 바꾸자는 요청, 또는 다른 직군의 말이나 기술 용어 · 지연 이유를 쉽게 설명해 달라는 부탁",
    "report": "개발자가 자기가 한 작업을 비개발자(기획 · QA · 디자인)에게 진행 보고로 보내 달라고 부탁",
    "files": "내 PC의 파일 · 폴더 정리, 문서나 캡처 속 글자로 파일 찾기",
    "meeting": "회의 내용 · 녹음 · 메모를 결정, 보류, 할 일로 정리해 달라는 부탁",
    "out_of_scope": "팀 협업과 관계없는 개인 일: 개인 메일, 예산안, 날씨, 여행, 투자, 글쓰기 대행",
    "chat": "인사, 감사, 앱 사용법 질문, 어떻게 말하면 좋을지 묻는 조언 질문",
    "unclear": "무엇을 원하는지 알 수 없는 아주 짧거나 모호한 말",
}
PROMPT = """쇼핑몰 앱을 만드는 팀(기획 · QA · 디자인 · 개발 · 영업)이 팀 채팅에서 AI 매니저에게 하는 말을 만든다.
종류: {desc}
조건:
- 서로 다른 문장 {n}개. 짧은 말과 두세 문장짜리 긴 말을 섞는다
- 존댓말과 반말, 사람 이름, 화면 이름, 숫자, 따옴표 인용을 골고루 섞는다
- 실제 사람이 채팅에 치는 것처럼 쓴다. 번호나 설명 없이 JSON 문자열 배열 하나로만 답한다"""


def ask(model: str, prompt: str) -> list[str]:
    # format=json 을 주면 긴 답에서 500 이 나서, 글로 받고 [ ... ] 부분만 읽는다
    body = json.dumps({"model": model, "prompt": prompt, "stream": False, "think": False,
                       "options": {"temperature": 0.9}}).encode()
    req = urllib.request.Request("http://127.0.0.1:11434/api/generate", body, {"Content-Type": "application/json"})
    try:
        text = json.loads(urllib.request.urlopen(req, timeout=600).read())["response"]
        data = json.loads(text[text.index("["):text.rindex("]") + 1])
    except (urllib.error.HTTPError, ValueError):
        return []
    return [s.strip() for s in data if isinstance(s, str) and 2 <= len(s.strip()) <= 200]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="qwen3.5:4b")
    ap.add_argument("--per-intent", type=int, default=60)
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    known = {t for t, _ in read_tsv(HERE / "data" / "train.tsv") + read_tsv(HERE / "data" / "dev.tsv")}
    scenarios = [t for _, t, _ in read_scenarios()]
    rows: list[tuple[str, str]] = []
    for intent in INTENTS:
        got: list[str] = []
        for _ in range(4):   # 한 번에 다 안 나오면 몇 번 더
            if len(got) >= args.per_intent:
                break
            for s in ask(args.model, PROMPT.format(desc=DESC[intent], n=30)):
                s = re.sub(r"\s+", " ", s)
                if s in known or s in got or any(similar(s, x) for x in scenarios):
                    continue
                got.append(s)
        rows += [(intent, s) for s in got[:args.per_intent]]
        print(f"{intent}: {len(got[:args.per_intent])}")

    random.Random(args.seed).shuffle(rows)
    cut = int(len(rows) * 0.7)
    for name, part in (("gen_train.tsv", rows[:cut]), ("gen_test.tsv", rows[cut:])):
        with (HERE / "data" / name).open("w", encoding="utf-8") as f:
            f.write("intent\ttext\n")
            f.writelines(f"{i}\t{t}\n" for i, t in sorted(part))
    print(f"학습 {cut} · 시험 {len(rows) - cut}")


if __name__ == "__main__":
    main()
