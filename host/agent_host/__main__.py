"""`python -m agent_host` — 호스트를 127.0.0.1:8765에 띄운다.

서버 호스트로 띄울 때만 환경 변수로 바꾼다(없으면 지금과 같다):
  AGENT_HOST_BIND · AGENT_HOST_PORT · AGENT_HOST_DB — 바인딩 · 포트 · DB 위치
  AGENT_HOST_AGENTS(쉼표로 켤 직원, 예: tracker) · AGENT_HOST_CLIENT(모델 호출 기록의 «보낸 쪽», 기본 local-host)
  CALL_LOG_URL — 호출 기록을 보낼 게이트웨이. OpenAI 로 바로 가는 LLM 호출과 STT · 임베딩 호출(#187)을 보낸다
                 (못 보내면 모아 두었다가 다시, agent_host/call_log.py)
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

import uvicorn
from dotenv import load_dotenv

from agent_host.api import create_app
from agent_host.call_log import ServiceLog, call_log_from_env, start_background, turn_log_from_env
from agent_host.llm import OpenAILLM

HOST_DIR = Path(__file__).resolve().parent.parent


def settings(env: Mapping[str, str], home: Path | None = None) -> dict:
    """바인딩 · 포트 · DB 위치. home 은 DB 기본 위치의 부모(윈도우는 LOCALAPPDATA, 그 밖은 홈)."""
    if home is None:
        home = Path(env.get("LOCALAPPDATA") or os.path.expanduser("~"))
    return {"bind": env.get("AGENT_HOST_BIND") or "127.0.0.1",
            "port": int(env.get("AGENT_HOST_PORT") or 8765),
            "db": Path(env.get("AGENT_HOST_DB") or Path(home) / "AgentHost" / "host.db")}


def main() -> None:
    load_dotenv(HOST_DIR / ".env")
    s = settings(os.environ)
    llm = OpenAILLM(os.getenv("OPENAI_API_KEY"), os.getenv("OPENAI_MODEL"), os.getenv("OPENAI_BASE_URL") or None,
                    os.getenv("OPENAI_REASONING_EFFORT") or None)
    # 호출 기록을 팀 서버 게이트웨이로 보낸다(CALL_LOG_URL, 못 보내면 모아 두었다가 다시).
    # LLM 은 OpenAI 로 바로 갈 때만 감싸고(게이트웨이를 거치면 게이트웨이가 남긴다), STT · 임베딩은 늘 호스트가 남긴다
    llm, sender = call_log_from_env(os.environ, llm, s["db"])
    call_log = ServiceLog(sender.submit, os.getenv("AGENT_HOST_CLIENT") or "local-host") if sender else None
    # 경로 기록(턴마다 한 줄)도 같은 게이트웨이 POST /turns 로 올린다(#188). 로컬 trace.jsonl 사본은 그대로 남긴다
    turns = turn_log_from_env(os.environ, s["db"])
    # 핵심 흐름(의도 분류 → 노드)을 기본으로 켠다. AGENT_HOST_FLOW=0이면 예전처럼 모델이 도구를 고른다
    flow = os.getenv("AGENT_HOST_FLOW", "1") != "0"
    app = create_app(HOST_DIR, llm, s["db"], flow=flow, call_log=call_log, turn_sink=turns.submit if turns else None)
    for out in (sender, turns):
        if out:
            start_background(app, out)
    uvicorn.run(app, host=s["bind"], port=s["port"])


if __name__ == "__main__":
    main()
