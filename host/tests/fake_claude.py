"""대본대로 stream-json 을 내는 가짜 claude. 시험 전용.

FAKE_CLAUDE_PLAN 의 JSON 칸:
  runs: 실행마다 쓸 대본 목록(칸: events · exit · stderr · hang · delay). 모자라면 마지막 것을 되풀이
  record: 받은 인자 · 표준 입력 · 환경 변수 이름 · 시작 폴더 · pid · 지시문 파일 내용을 한 줄씩 남길 파일
  auth: `auth status` 때 출력할 객체. auth_raw 가 있으면 그 글을 그대로 출력한다
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path


def main() -> int:
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    plan = json.loads(Path(os.environ["FAKE_CLAUDE_PLAN"]).read_text(encoding="utf-8"))
    args = sys.argv[1:]
    if args[:2] == ["auth", "status"]:
        if "auth_raw" in plan:
            print(plan["auth_raw"])
            return 0
        print(json.dumps(plan.get("auth", {"loggedIn": True, "email": "me@example.invalid"})))
        return 0

    system = ""
    if "--system-prompt-file" in args:
        system = Path(args[args.index("--system-prompt-file") + 1]).read_text(encoding="utf-8")
    body = sys.stdin.read()
    record = plan.get("record")
    done = 0
    if record:
        path = Path(record)
        done = len(path.read_text(encoding="utf-8").splitlines()) if path.exists() else 0
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"argv": args, "stdin": body, "system": system, "env": sorted(os.environ),
                                "cwd": os.getcwd(), "pid": os.getpid()}, ensure_ascii=False) + "\n")
    runs = plan.get("runs") or [{}]
    run = runs[min(done, len(runs) - 1)]
    for event in run.get("events", []):
        print(event if isinstance(event, str) else json.dumps(event, ensure_ascii=False), flush=True)
        time.sleep(run.get("delay", 0))
    if run.get("stderr"):
        print(run["stderr"], file=sys.stderr, flush=True)
    if run.get("hang"):
        time.sleep(120)
    return int(run.get("exit", 0))


if __name__ == "__main__":
    sys.exit(main())
