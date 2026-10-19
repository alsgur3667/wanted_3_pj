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
    uvicorn.run(create_app(HOST_DIR, llm, db_path), host="127.0.0.1", port=8765)


if __name__ == "__main__":
    main()
