"""호스트 API. localhost에서만 열리고, Flutter 앱이 부른다.

다른 웹사이트가 사용자 브라우저를 통해 이 API를 부르지 못하게, Host가 localhost가 아니면
거부하고, `/health` 외에는
`X-Agent-Host: 1` 헤더를 요구한다. 브라우저는 다른 사이트의 페이지가 이런 헤더를
붙이려 하면 사전 요청(preflight)을 보내고, CORS가 localhost 밖 Origin을 막는다.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel

from agent_host.approvals import ApprovalBroker
from agent_host.llm import LLM
from agent_host.orchestrator import Orchestrator
from agent_host.presets import DEFAULT_PRESET, load_presets
from agent_host.registry import load_agents
from agent_host.spec import Agent
from agent_host.store import Store, effective_settings, missing_required, validate_settings
from agent_host.team import TeamService, default_source

HEADER = "X-Agent-Host"
LOCAL_ORIGIN = r"^http://(localhost|127\.0\.0\.1)(:\d+)?$"
DEFAULT_CHANNELS = ["요청", "회의", "진행"]
REPO_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


class SettingsBody(BaseModel):
    values: dict


class NewConversation(BaseModel):
    preset_id: str = DEFAULT_PRESET


class NewMessage(BaseModel):
    text: str
    preset_id: str = DEFAULT_PRESET


class Decision(BaseModel):
    approve: bool


class TeamConfig(BaseModel):
    repo: str | None = None
    me: str | None = None


class NewChannel(BaseModel):
    name: str
    preset_id: str = DEFAULT_PRESET


def create_app(host_dir: Path, llm: LLM, db_path: Path, team_source=None) -> FastAPI:
    host_dir = Path(host_dir)
    if str(host_dir) not in sys.path:
        sys.path.insert(0, str(host_dir))  # 에이전트가 fileflow·agent_host를 import한다

    registry = load_agents(host_dir / "agents")
    presets = load_presets(host_dir / "presets", known_agents=registry.agents.keys())
    store = Store(db_path)
    approvals = ApprovalBroker()
    teams = TeamService(team_source or default_source())

    def team_status() -> dict:
        return teams.status(repo=store.get_config("team_repo"), me=store.get_config("me"))

    def team_context() -> str:
        return teams.prompt(repo=store.get_config("team_repo"), me=store.get_config("me"))

    orchestrator = Orchestrator(registry, presets, store, llm, approvals, context=team_context)

    app = FastAPI(title="Agent Host")

    @app.middleware("http")
    async def require_header(request: Request, call_next):
        if request.method != "OPTIONS" and request.url.path != "/health" and request.headers.get(HEADER) != "1":
            return JSONResponse({"detail": f"{HEADER} 헤더가 필요하다"}, status_code=403)
        return await call_next(request)

    # DNS 리바인딩 막기: 공격자 도메인이 127.0.0.1을 가리키게 바뀌면 그 페이지는 같은 출처라
    # 헤더를 붙일 수 있다. 하지만 Host 헤더는 공격자 도메인 그대로라 여기서 걸린다
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    # 나중에 붙인 미들웨어가 바깥에서 먼저 돈다: 사전 요청은 CORS가 먼저 처리한다
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=LOCAL_ORIGIN,
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=[HEADER, "Content-Type"],
    )

    def agent_view(agent: Agent, preset_id: str) -> dict:
        preset = presets.get(preset_id) or presets[DEFAULT_PRESET]
        values = effective_settings(agent, preset, store.saved_settings(agent.id))
        return {
            "id": agent.id,
            "name": agent.name,
            "description": agent.description,
            "settings": [
                {"key": s.key, "label": s.label, "type": s.type, "required": s.required,
                 "default": s.default, "choices": list(s.choices)}
                for s in agent.settings
            ],
            "values": values,
            "missing": missing_required(agent, values),
        }

    def conversation_or_404(conversation_id: str) -> dict:
        conv = store.get_conversation(conversation_id)
        if conv is None:
            raise HTTPException(404, "대화가 없다")
        return conv

    def preset_or_422(preset_id: str) -> str:
        if preset_id not in presets:
            raise HTTPException(422, f"프리셋이 없다: {preset_id}")
        return preset_id

    @app.get("/health")
    async def health():
        return {"ok": True}

    @app.get("/agents")
    async def agents(preset_id: str = DEFAULT_PRESET):
        return {
            "agents": [agent_view(a, preset_id) for a in registry.agents.values()],
            "failures": registry.failures,
        }

    @app.put("/agents/{agent_id}/settings")
    async def save_settings(agent_id: str, body: SettingsBody):
        agent = registry.agents.get(agent_id)
        if agent is None:
            raise HTTPException(404, "에이전트가 없다")
        try:
            values = validate_settings(agent, body.values)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        store.save_settings(agent_id, {**store.saved_settings(agent_id), **values})
        return agent_view(agent, DEFAULT_PRESET)

    @app.get("/presets")
    async def list_presets():
        return [{"id": p.id, "name": p.name, "agents": p.agents} for p in presets.values()]

    @app.get("/conversations")
    async def list_conversations():
        return store.list_conversations()

    @app.post("/conversations")
    async def create_conversation(body: NewConversation):
        return store.create_conversation(preset_or_422(body.preset_id))

    @app.get("/conversations/{conversation_id}")
    async def get_conversation(conversation_id: str):
        return {"conversation": conversation_or_404(conversation_id), "messages": store.messages(conversation_id)}

    @app.post("/conversations/{conversation_id}/messages")
    async def send_message(conversation_id: str, body: NewMessage):
        conversation_or_404(conversation_id)
        preset_or_422(body.preset_id)

        async def frames():
            turn = orchestrator.run_turn(conversation_id, body.text, body.preset_id)
            try:
                async for event in turn:
                    yield f"event: {event['type']}\ndata: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"
            finally:
                await turn.aclose()  # 연결이 끊겨도 대기 중 승인을 거절로 정리한다

        return StreamingResponse(frames(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

    @app.get("/team")
    async def get_team():
        return team_status()

    @app.put("/team/config")
    async def set_team_config(body: TeamConfig):
        if body.repo is not None:
            repo = body.repo.strip()
            if repo and not REPO_PATTERN.match(repo):
                raise HTTPException(422, "저장소는 owner/name 형식이어야 한다")
            store.set_config("team_repo", repo)
        if body.me is not None:
            store.set_config("me", body.me.strip())
        return team_status()

    @app.get("/channels")
    async def list_channels():
        return store.ensure_channels(DEFAULT_CHANNELS, DEFAULT_PRESET)

    @app.post("/channels", status_code=201)
    async def create_channel(body: NewChannel):
        name = body.name.strip().lstrip("#").strip()
        if not name or len(name) > 20:
            raise HTTPException(422, "채널 이름은 1~20자여야 한다")
        store.ensure_channels(DEFAULT_CHANNELS, DEFAULT_PRESET)
        try:
            return store.create_channel(name, preset_or_422(body.preset_id))
        except ValueError as e:
            raise HTTPException(409, str(e)) from e

    @app.post("/approvals/{approval_id}")
    async def decide(approval_id: str, body: Decision):
        if not approvals.resolve(approval_id, body.approve):
            raise HTTPException(404, "대기 중인 승인이 없다")
        return {"ok": True}

    return app
