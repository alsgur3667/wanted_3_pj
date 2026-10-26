"""`python -m agent_host` — 호스트를 127.0.0.1:8765에 띄운다.

서버 호스트로 띄울 때만 환경 변수로 바꾼다(없으면 지금과 같다):
  AGENT_HOST_BIND · AGENT_HOST_PORT · AGENT_HOST_DB — 바인딩 · 포트 · DB 위치
  AGENT_HOST_AGENTS(쉼표로 켤 직원, 예: tracker) · AGENT_HOST_CLIENT(모델 호출 기록의 «보낸 쪽», 기본 local-host)
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

import uvicorn
from dotenv import load_dotenv

from agent_host.api import create_app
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
    # 핵심 흐름(의도 분류 → 노드)을 기본으로 켠다. AGENT_HOST_FLOW=0이면 예전처럼 모델이 도구를 고른다
    flow = os.getenv("AGENT_HOST_FLOW", "1") != "0"
    uvicorn.run(create_app(HOST_DIR, llm, s["db"], flow=flow), host=s["bind"], port=s["port"])


if __name__ == "__main__":
    main()
