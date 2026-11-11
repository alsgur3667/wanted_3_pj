"""`python -m agent_host` — 호스트를 127.0.0.1:8765에 띄운다.

서버 호스트로 띄울 때만 환경 변수로 바꾼다(없으면 지금과 같다):
  AGENT_HOST_BIND · AGENT_HOST_PORT · AGENT_HOST_DB — 바인딩 · 포트 · DB 위치
  AGENT_HOST_AGENTS(쉼표로 켤 직원, 예: tracker) · AGENT_HOST_CLIENT(모델 호출 기록의 «보낸 쪽», 기본 local-host)
  AGENT_HOST_PARENT_PID · AGENT_HOST_LOG — 앱이 띄울 때 넘긴다. 앱이 사라지면 끝나고, 기록을 이 파일에 남긴다
  CALL_LOG_URL — 호출 기록을 보낼 게이트웨이. OpenAI 로 바로 가는 LLM 호출과 STT · 임베딩 호출(#187)을 보낸다
                 (못 보내면 모아 두었다가 다시, agent_host/call_log.py)
"""

from __future__ import annotations

import os
import shutil
from collections.abc import Mapping
from pathlib import Path

import uvicorn
from dotenv import load_dotenv

from agent_host.api import create_app
from agent_host.call_log import (ServiceLog, call_log_from_env, call_sender_from_env, start_background,
                                 turn_log_from_env, wrap_for_log)
from agent_host.llm import OpenAILLM, SwitchLLM, models_from_env
from agent_host.parent_watch import end_this_process, parent_pid_from_env, redirect_output, watch_parent

HOST_DIR = Path(__file__).resolve().parent.parent


def settings(env: Mapping[str, str], home: Path | None = None) -> dict:
    """바인딩 · 포트 · DB 위치. home 은 DB 기본 위치의 부모(윈도우는 LOCALAPPDATA, 그 밖은 홈)."""
    if home is None:
        home = Path(env.get("LOCALAPPDATA") or os.path.expanduser("~"))
    return {"bind": env.get("AGENT_HOST_BIND") or "127.0.0.1",
            "port": int(env.get("AGENT_HOST_PORT") or 8765),
            "db": Path(env.get("AGENT_HOST_DB") or Path(home) / "AgentHost" / "host.db")}


def llm_from_env(env: Mapping[str, str], db_path: Path, which=lambda _: None):
    """(모델 연결, 호출 기록 보내는 쪽). LLM_SERVER_* · LLM_GPT_* 가 있으면 둘을 바꿔 쓰는 SwitchLLM(앱 드롭다운 ·
    demo-host.bat, 켤 때 LLM_DEFAULT), 없으면 예전처럼 OPENAI_* 한 벌.
    호출 기록(CALL_LOG_URL): 게이트웨이를 거치는 모델은 게이트웨이가 남기고, 그 밖(GPT)은 호스트가 보낸다(두 번 남지 않게)."""
    picked = models_from_env(env, which)
    if picked is None:
        llm = OpenAILLM(env.get("OPENAI_API_KEY"), env.get("OPENAI_MODEL"), env.get("OPENAI_BASE_URL") or None,
                        env.get("OPENAI_REASONING_EFFORT") or None)
        return call_log_from_env(env, llm, db_path)
    models, choice = picked
    sender = call_sender_from_env(env, db_path)
    if sender:
        models = {k: wrap_for_log(m, sender, env) for k, m in models.items()}
    return SwitchLLM(models, choice), sender


def main() -> None:
    # 앱이 띄운 호스트(HostSupervisor): 창이 없으니 기록은 파일로, 앱이 사라지면 함께 끝난다
    if log_path := os.getenv("AGENT_HOST_LOG"):
        redirect_output(Path(log_path))
    if (parent := parent_pid_from_env(os.environ)) is not None:
        watch_parent(parent, end_this_process)
    load_dotenv(HOST_DIR / ".env")
    s = settings(os.environ)
    # 호출 기록을 팀 서버 게이트웨이로 보낸다(CALL_LOG_URL, 못 보내면 모아 두었다가 다시). STT · 임베딩은 늘 호스트가 남긴다
    llm, sender = llm_from_env(os.environ, s["db"], which=shutil.which)
    call_log = ServiceLog(sender.submit, os.getenv("AGENT_HOST_CLIENT") or "local-host") if sender else None
    # 경로 기록(턴마다 한 줄)도 같은 게이트웨이 POST /turns 로 올린다(#188). 로컬 trace.jsonl 사본은 그대로 남긴다
    turns = turn_log_from_env(os.environ, s["db"])
    # 핵심 흐름(의도 분류 → 노드)을 기본으로 켠다. AGENT_HOST_FLOW=0이면 예전처럼 모델이 도구를 고른다
    flow = os.getenv("AGENT_HOST_FLOW", "1") != "0"
    app = create_app(HOST_DIR, llm, s["db"], flow=flow, call_log=call_log, turn_sink=turns.submit if turns else None,
                     automation_revive=True)     # 대기열 되살리기는 실제 호스트만 한다(11/11)
    for out in (sender, turns):
        if out:
            start_background(app, out)
    uvicorn.run(app, host=s["bind"], port=s["port"])


if __name__ == "__main__":
    main()
