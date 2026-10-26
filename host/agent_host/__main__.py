"""`python -m agent_host` — 호스트를 127.0.0.1:8765에 띄운다."""

from __future__ import annotations

import os
from pathlib import Path

import uvicorn
from dotenv import load_dotenv

from agent_host.api import create_app
from agent_host.llm import OpenAILLM

HOST_DIR = Path(__file__).resolve().parent.parent


def main() -> None:
    load_dotenv(HOST_DIR / ".env")
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    db_path = Path(os.environ.get("AGENT_HOST_DB") or Path(base) / "AgentHost" / "host.db")
    llm = OpenAILLM(os.getenv("OPENAI_API_KEY"), os.getenv("OPENAI_MODEL"), os.getenv("OPENAI_BASE_URL") or None)
    # 핵심 흐름(의도 분류 → 노드)을 기본으로 켠다. AGENT_HOST_FLOW=0이면 예전처럼 모델이 도구를 고른다
    flow = os.getenv("AGENT_HOST_FLOW", "1") != "0"
    uvicorn.run(create_app(HOST_DIR, llm, db_path, flow=flow), host="127.0.0.1", port=8765)


if __name__ == "__main__":
    main()
