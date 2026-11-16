"""호스트 API. localhost에서만 열리고, Flutter 앱이 부른다.

다른 웹사이트가 사용자 브라우저를 통해 이 API를 부르지 못하게, Host가 localhost가 아니면
거부하고, `/health` 외에는
`X-Agent-Host: 1` 헤더를 요구한다. 브라우저는 다른 사이트의 페이지가 이런 헤더를
붙이려 하면 사전 요청(preflight)을 보내고, CORS가 localhost 밖 Origin을 막는다.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, ValidationError, field_validator

from agent_host.approvals import ApprovalBroker
from agent_host.automation_api import create_automation_router
from agent_host.jobs.records import jobs_home
from agent_host.attachments import MAX_IMAGES, AttachmentError, Attachments
from agent_host.picker import pick
from agent_host import attachments as att_mod
from agent_host import feedback
from agent_host.cli_llm import ALIASES as CLI_ALIASES
from agent_host.diarize import diarizer_from_env
from agent_host.embed import embedder_from_env
from agent_host import demo_reset
from agent_host.jsonl_keep import JsonlFile
from agent_host.issue_format import DEFAULT_FORMATS
from agent_host.transcribe import AUDIO_EXT, stt_from_env
from agent_host.llm import LLM
from agent_host.orchestrator import Orchestrator
from agent_host.presets import DEFAULT_PRESET, load_presets
from agent_host.project import Workspace, mentions_manager, restore_team_project
from agent_host.registry import load_agents
from agent_host.schedule import restore_prefix, today_kst
from agent_host.schedule_service import ScheduleService, plain_milestone_name
from agent_host.spec import Agent, ToolContext, ToolError
from agent_host.status import gpu_status, probe_model
from agent_host.store import Store, effective_settings, missing_required, validate_settings
from agent_host.summary import build_summary, validate_summary
from agent_host.team import TeamService, default_source
from agent_host.trace import TraceLog
from agent_host.credentials import CredentialError, Credentials, default_keyring
from agent_host.trackers import (CREDENTIAL_FIELDS, ENV_KEYS, KINDS, TARGET_HINTS, TrackerError, configured,
                                 notion_databases, notion_id, urllib_http)

HEADER = "X-Agent-Host"
ACCOUNT = "X-Agency-Account"  # 지금 앱을 쓰는 사람(데모 계정 id). 비밀번호 없이 고르기만 한다
HOST_SETTINGS = "_host"   # 호스트 자체 설정(고른 모델 · CLI 모델)을 settings 표에 넣을 때 쓰는 이름
LOCAL_ORIGIN = r"^http://(localhost|127\.0\.0\.1)(:\d+)?$"
REPO_PATTERN = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


class SummarySetting(BaseModel):
    enabled: bool


class ModelChoice(BaseModel):
    choice: str   # cli · server · gpt · auto


class CliModel(BaseModel):
    alias: str   # haiku · sonnet · opus


class DemoReset(BaseModel):
    numbers: list[int] = []     # 지울 GitHub 이슈 번호(GET /demo/reset 목록 안의 것만 지운다)
    page_ids: list[str] = []    # 휴지통으로 보낼 Notion 페이지 id


class SettingsBody(BaseModel):
    values: dict


class NewConversation(BaseModel):
    preset_id: str = DEFAULT_PRESET


class ArchiveBody(BaseModel):
    archived: bool = True


class NewMessage(BaseModel):
    text: str
    preset_id: str = DEFAULT_PRESET
    images: list[str] = []  # 첨부 이미지 경로(같은 PC). 호스트가 복사하고 OCR로 글자를 읽는다
    image_ids: list[str] = []  # 이미 올린 첨부(POST /uploads). 서버 호스트는 이것만 받는다
    audio_ids: list[str] = []  # 올린 회의 녹음(POST /uploads), 한 번에 하나. 받아쓴 뒤 지운다


class PrepareBody(BaseModel):
    path: str  # 같은 PC 의 이미지 경로


class UploadBody(BaseModel):
    name: str
    data: str  # base64
    text: str = ""  # 로컬 호스트가 읽은 이미지 속 글자
    error: str | None = None


class PickBody(BaseModel):
    kind: str  # images · folder


class ToolRun(BaseModel):
    args: dict = {}
    preview: bool = False


# 화면(파일 정리 · 검색)에서 바로 부르는 도구. 색인은 화면에서 미리보기를 보여 준 뒤 사용자가 눌러야 실행한다
UI_TOOLS = {("fileflow", "index_files"), ("fileflow", "search_content"), ("fileflow", "index_status"),
            ("fileflow", "answer_layout")}


NOTE_CHARS = 2000


class Decision(BaseModel):
    approve: bool
    note: str | None = None   # 거절에 실어 보내는 고칠 말. 매니저가 같은 단계에서 반영해 다시 제안한다

    @field_validator("note")
    @classmethod
    def _tidy_note(cls, value: str | None) -> str | None:
        value = (value or "").strip()[:NOTE_CHARS]
        return value or None


class NewChannel(BaseModel):
    name: str
    preset_id: str = DEFAULT_PRESET


ISSUE_FORMAT_CHARS = 4000


class ProjectBody(BaseModel):
    name: str
    guide: str = ""
    members: list[str] = []
    issue_format: dict[str, str] | None = None   # 종류 → 이슈 본문 형식. 주지 않으면 저장한 형식을 그대로 둔다


class Login(BaseModel):
    id: str
    password: str


class Connection(BaseModel):
    tracker: str = "none"
    target: str = ""


class ScheduleBody(BaseModel):
    title: str
    due_on: str | None = None   # YYYY-MM-DD
    description: str = ""


class IssueNumbers(BaseModel):
    issue_numbers: list[int]


class CredentialBody(BaseModel):
    values: dict[str, str] = {}


_AUTO = object()   # credential_ring 기본값: 로컬 호스트면 윈도우 자격 증명 관리자, 서버 · 시험이면 없음


def create_app(host_dir: Path, llm: LLM, db_path: Path, team_source=None, tracker_env=None,
               tracker_http=urllib_http, model_probe=None, gpu_probe=None, ocr=None, picker=pick,
               flow: bool = False, require_token: bool | None = None, stt=None, credential_ring=_AUTO,
               call_log=None, turn_sink=None, automation_launch=None, automation_alive=None, automation_me=None,
               automation_gh=None, automation_spawn_queue=None, automation_issue_gh=None, automation_clone_gh=None, automation_trash=None,
               automation_revive: bool = False) -> FastAPI:
    host_dir = Path(host_dir)
    if str(host_dir) not in sys.path:
        sys.path.insert(0, str(host_dir))  # 에이전트가 fileflow·agent_host를 import한다

    only = {a.strip() for a in os.environ.get("AGENT_HOST_AGENTS", "").split(",") if a.strip()} or None
    registry = load_agents(host_dir / "agents", only=only)
    presets = load_presets(host_dir / "prompts" / "presets", known_agents=registry.agents.keys())
    store = Store(db_path)
    store.ensure_demo(DEFAULT_PRESET)
    attachments = Attachments(Path(db_path).parent / "uploads", **({"ocr": ocr} if ocr else {}))
    attachments.sweep_audio()   # 지난번에 보내지 못하고 남은 녹음(1시간 넘은 것)을 지운다
    approvals = ApprovalBroker()
    if require_token is None:
        require_token = os.environ.get("AGENT_HOST_BIND", "127.0.0.1") not in ("127.0.0.1", "localhost")
    # 작업 도구 토큰: host/.env 위에 앱 설정에서 넣은 값(윈도우 자격 증명 관리자)을 얹는다. 서버 호스트는 받지 않는다
    if credential_ring is _AUTO:
        credential_ring = default_keyring() if tracker_env is None and not require_token else None
    managed = {k for keys in ENV_KEYS.values() for k in keys}
    env = Credentials(os.environ if tracker_env is None else tracker_env, credential_ring, managed)
    teams = TeamService(team_source or default_source())
    # 비슷한 이슈 찾기 임베딩(#151): 작업 도구 토큰과 달리 시험 · 시나리오도 셸의 EMBED_BASE_URL 을 따른다
    embedder = embedder_from_env(os.environ)
    if embedder is not None:
        embedder.log = call_log   # 호출 기록(#187, call_log.ServiceLog). 없으면 남기지 않는다
    workspace = Workspace(store, teams, env=env, http=tracker_http, embedder=embedder)

    # 앱에서 고른 모델을 다음 실행에도 쓴다. LLM_FORCE(demo-host.bat 인자)만 그보다 앞선다
    def save_host_setting(key: str, value: str) -> None:
        store.save_settings(HOST_SETTINGS, {**store.saved_settings(HOST_SETTINGS), key: value})

    def cli_model():
        return (getattr(llm, "models", None) or {}).get("cli")

    saved_host = store.saved_settings(HOST_SETTINGS)
    if hasattr(llm, "options") and saved_host.get("model_choice") and not env.get("LLM_FORCE"):
        try:
            llm.set_choice(saved_host["model_choice"])
        except ValueError:
            pass   # 저장한 모델을 지금은 쓸 수 없다
    if cli_model() is not None and saved_host.get("cli_alias"):
        try:
            cli_model().set_alias(saved_host["cli_alias"])
        except ValueError:
            pass
    restore_team_project(store, teams, DEFAULT_PRESET)
    # 경로 기록(턴마다 한 줄): DB 옆 trace.jsonl. 시나리오 채점 · 대시보드가 읽는다(설계 2026-10-26 5절)
    # turn_sink(#188): 같은 줄을 게이트웨이 turns 표로도 보낸다(로컬 · 서버 호스트 모두, CALL_LOG_URL 이 있을 때)
    tracer = TraceLog(os.environ.get("AGENT_HOST_TRACE") or Path(db_path).parent / "trace.jsonl", sink=turn_sink,
                      client=os.environ.get("AGENT_HOST_CLIENT") or "local-host")
    if stt is None:
        stt = stt_from_env(os.environ)
    if stt is not None and call_log is not None:
        stt.log = call_log
    orchestrator = Orchestrator(registry, presets, store, llm, approvals, workspace=workspace, flow=flow,
                                tracer=tracer, client=os.environ.get("AGENT_HOST_CLIENT") or "local-host",
                                stt=stt, attachments=attachments,
                                diarizer=diarizer_from_env(os.environ) if stt else None,
                                stt_prompt=os.environ.get("STT_PROMPT") == "1")

    # 서버 호스트(바인딩이 127.0.0.1 밖)는 로그인 토큰으로 사람을 정한다. 로컬 호스트는 지금처럼 계정 헤더만 본다(위에서 정함)

    app = FastAPI(title="Agent Host")

    def token_account(request: Request) -> str | None:
        """토큰의 계정. 토큰이 없거나 틀렸거나, 계정 헤더가 토큰의 계정과 다르면 None."""
        auth = request.headers.get("Authorization", "")
        owner = store.session_account(auth[7:]) if auth.startswith("Bearer ") and len(auth) > 7 else None
        claimed = request.headers.get(ACCOUNT)
        return None if owner is None or (claimed and claimed != owner) else owner

    @app.middleware("http")
    async def require_header(request: Request, call_next):
        # 첨부 이미지 미리보기(/uploads/<임의 id>)는 <img>로 그리므로 헤더 없이 연다
        public = request.url.path == "/health" or (request.method == "GET" and request.url.path.startswith("/uploads/"))
        if request.method != "OPTIONS" and not public and request.headers.get(HEADER) != "1":
            return JSONResponse({"detail": f"{HEADER} 헤더가 필요하다"}, status_code=403)
        # 로그인 화면이 먼저 부르는 목록(프리셋 · 직원 · 작업 도구 종류 · 계정)은 조회만 토큰 없이 연다
        before_login = public or request.url.path == "/login" or (
            request.method == "GET" and request.url.path in ("/accounts", "/presets", "/agents", "/trackers"))
        if require_token and request.method != "OPTIONS" and not before_login and token_account(request) is None:
            return JSONResponse({"detail": "로그인이 필요하다(토큰이 없거나 기한이 지났거나 계정이 다르다)"}, status_code=401)
        return await call_next(request)

    # 요청 기록(작업 11): 서버 호스트는 기본으로, 로컬 호스트는 AGENT_HOST_REQUEST_LOG 를 줄 때만 남긴다.
    # 한 줄 = 시각 · 누가 · 메서드 · 경로 · 상태 · 걸린 ms(스트리밍은 첫 응답까지). 토큰 · 본문은 남기지 않는다
    request_log = os.environ.get("AGENT_HOST_REQUEST_LOG") or (Path(db_path).parent / "requests.jsonl" if require_token else None)
    request_file = JsonlFile(request_log) if request_log else None   # 30일이 지난 줄은 지운다(#187)

    @app.middleware("http")
    async def log_request(request: Request, call_next):
        if request_log is None or request.method == "OPTIONS":
            return await call_next(request)
        started = time.perf_counter()
        response = await call_next(request)
        who = token_account(request) if require_token else request.headers.get(ACCOUNT)
        row = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "account": who,
               "method": request.method, "path": request.url.path, "status": response.status_code,
               "ms": round((time.perf_counter() - started) * 1000, 1)}
        try:
            request_file.append(row)
        except OSError as e:   # 기록을 못 남겨도 요청은 그대로 처리한다
            print(f"요청 기록 실패: {e}", file=sys.stderr)
        return response

    # DNS 리바인딩 막기: 공격자 도메인이 127.0.0.1을 가리키게 바뀌면 그 페이지는 같은 출처라
    # 헤더를 붙일 수 있다. 하지만 Host 헤더는 공격자 도메인 그대로라 여기서 걸린다
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
    # 나중에 붙인 미들웨어가 바깥에서 먼저 돈다: 사전 요청은 CORS가 먼저 처리한다
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=LOCAL_ORIGIN,
        allow_methods=["GET", "POST", "PUT", "DELETE"],     # DELETE: 대기열에서 빼기(11/11)
        allow_headers=[HEADER, ACCOUNT, "Authorization", "Content-Type"],
    )

    if not require_token:   # 자동화 기록은 이 PC 의 것이다. 서버 호스트에는 경로를 만들지 않는다
        app.include_router(create_automation_router(jobs_home, store, launch=automation_launch, alive=automation_alive, me=automation_me,
                                                gh=automation_gh, spawn_queue=automation_spawn_queue, issue_gh=automation_issue_gh, clone_gh=automation_clone_gh, trash=automation_trash,
                                                revive_on_start=automation_revive))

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

    def account_of(request: Request) -> str | None:
        if require_token:
            return token_account(request)
        account = request.headers.get(ACCOUNT)
        return account if account and store.get_account(account) else None

    def account_or_401(request: Request) -> str:
        account = account_of(request)
        if account is None:
            raise HTTPException(401, "계정을 먼저 고른다")
        return account

    def project_or_404(project_id: str) -> dict:
        project = store.get_project(project_id)
        if project is None:
            raise HTTPException(404, "프로젝트가 없다")
        return project

    def checked(body: ProjectBody, me: str) -> dict:
        name = body.name.strip()
        if not name or len(name) > 30:
            raise HTTPException(422, "프로젝트 이름은 1~30자여야 한다")
        known = {a["id"] for a in store.list_accounts()}
        unknown = [m for m in body.members if m not in known]
        if unknown:
            raise HTTPException(422, f"모르는 계정: {', '.join(unknown)}")
        members = list(dict.fromkeys([*body.members, me]))  # 만든 · 고친 사람은 늘 구성원
        fields = {"name": name, "guide": body.guide.strip(), "members": members}
        if body.issue_format is not None:
            wrong = [k for k in body.issue_format if k not in DEFAULT_FORMATS]
            if wrong or any(len(t) > ISSUE_FORMAT_CHARS for t in body.issue_format.values()):
                raise HTTPException(422, f"이슈 형식은 {' · '.join(DEFAULT_FORMATS)} 종류만, 형식마다 {ISSUE_FORMAT_CHARS}자까지")
            fields["issue_format"] = {k: t for k, t in body.issue_format.items() if t.strip()}
        return fields

    def preset_or_422(preset_id: str) -> str:
        if preset_id not in presets:
            raise HTTPException(422, f"프리셋이 없다: {preset_id}")
        return preset_id

    @app.get("/health")
    async def health():
        return {"ok": True, "service": "agent-host"}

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
    async def list_conversations(request: Request, archived: bool = False):
        """계정을 고른 앱에는 그 사람의 «내 대화»(프로젝트 밖)만 준다. archived=true 면 보관함."""
        return store.list_conversations(owner=account_of(request), archived=archived)

    def my_personal_or_error(conversation_id: str, request: Request) -> dict:
        """보관 · 삭제는 내 «내 대화»만. 프로젝트 채널 · 팀 채팅은 여러 사람이 본다."""
        conv = conversation_or_404(conversation_id)
        if conv.get("project_id"):
            raise HTTPException(422, "프로젝트 채널 · 팀 채팅은 보관하거나 지우지 않는다")
        if conv.get("owner") != account_of(request):
            raise HTTPException(403, "내 대화만 보관하거나 지울 수 있다")
        return conv

    @app.put("/conversations/{conversation_id}/archive")
    async def archive_conversation(conversation_id: str, body: ArchiveBody, request: Request):
        """내 대화를 보관함에 넣거나(archived=true) 되돌린다."""
        my_personal_or_error(conversation_id, request)
        store.set_archived(conversation_id, body.archived)
        return store.get_conversation(conversation_id)

    @app.delete("/conversations/{conversation_id}", status_code=204)
    async def delete_conversation(conversation_id: str, request: Request):
        """보관함에 있는 내 대화를 완전히 지운다. 보관하지 않은 대화는 지우지 않는다(실수로 지우지 않게)."""
        conv = my_personal_or_error(conversation_id, request)
        if not conv.get("archived"):
            raise HTTPException(409, "보관함에 넣은 대화만 완전히 지운다")
        store.delete_conversation(conversation_id)

    @app.post("/conversations")
    async def create_conversation(body: NewConversation, request: Request):
        return store.create_conversation(preset_or_422(body.preset_id), owner=account_of(request))

    @app.get("/recent")
    async def recent(request: Request):
        return store.recent(account_or_401(request))

    @app.get("/status")
    async def status():
        """홈 오른쪽 · 모델 관리 화면: 모델이 답하는지, 서버 GPU 숫자(연결 전이면 이유만)."""
        model = await asyncio.to_thread(model_probe or (lambda: probe_model(llm)))
        gpu = await asyncio.to_thread(gpu_probe or (lambda: gpu_status(env)))
        if hasattr(llm, "options"):   # 모델 전환(SwitchLLM): 지금 고른 것 · 마지막으로 답한 것
            model = {**model, "choice": llm.choice, "used": llm.used}
        return {"model": model, "gpu": gpu}

    @app.get("/model/choice")
    async def model_choice():
        """앱 «모델 관리» 드롭다운. 전환할 수 없는 호스트(OPENAI_* 한 벌)면 options 가 빈다."""
        if not hasattr(llm, "options"):
            return {"choice": None, "options": [], "used": None}
        return {"choice": llm.choice, "options": llm.options(), "used": llm.used}

    # --- 시연 기록 정리(11/02, demo_reset.py): 시연 패널 버튼 · scripts/reset_demo.py. 내 PC 호스트에서만 ---

    def demo_project() -> dict:
        if require_token:
            raise HTTPException(403, "시연 기록 정리는 내 PC 호스트에서만 한다")
        project = demo_reset.find_demo_project(store)
        if project is None:
            raise HTTPException(404, f"시연 프로젝트 «{demo_reset.DEMO_PROJECT}»가 없다")
        return project

    @app.get("/demo/reset")
    async def demo_reset_plan():
        """지울 목록(연습으로 생긴 GitHub 이슈 · Notion 페이지). 지우지 않는다."""
        return await asyncio.to_thread(demo_reset.plan_reset, demo_project(), env, tracker_http)

    @app.post("/demo/reset")
    async def demo_reset_run(body: DemoReset):
        """목록을 다시 만들어 그 안에 있는 것만 지운다(GitHub 이슈 삭제 · Notion 휴지통)."""
        return await asyncio.to_thread(demo_reset.run_reset, demo_project(), env, tracker_http, body.numbers,
                                       body.page_ids)

    @app.put("/model/choice")
    async def set_model_choice(body: ModelChoice):
        if not hasattr(llm, "options"):
            raise HTTPException(409, "이 호스트는 모델을 바꿀 수 없다(host/.env 에 LLM_SERVER_* · LLM_GPT_* 가 없다)")
        try:
            llm.set_choice(body.choice)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        save_host_setting("model_choice", body.choice)
        return {"choice": llm.choice, "options": llm.options(), "used": llm.used}

    def cli_model_view() -> dict:
        cli = cli_model()
        return {"available": cli is not None, "alias": cli.alias if cli is not None else None, "options": list(CLI_ALIASES)}

    if not require_token:     # 앱 «의견 보내기»(11/16 공유용 배포본)는 내 PC 호스트에만. 서버 호스트에서 진단을 읽거나 서버 폴더에 쓰지 않게
        feedback.attach(app, cli=cli_model_view)

    @app.get("/model/cli")
    async def get_cli_model():
        """앱 «모델 관리»의 CLI 모델 드롭다운."""
        return cli_model_view()

    @app.put("/model/cli")
    async def set_cli_model(body: CliModel):
        if cli_model() is None:
            raise HTTPException(409, "이 호스트에는 CLI 모델이 없다")
        try:
            cli_model().set_alias(body.alias)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        save_host_setting("cli_alias", body.alias)
        return cli_model_view()

    @app.get("/conversations/{conversation_id}")
    async def get_conversation(conversation_id: str):
        return {"conversation": conversation_or_404(conversation_id), "messages": store.messages(conversation_id)}

    async def check_attachments(conv: dict, body: NewMessage) -> tuple[list[dict], list[dict]]:
        """메시지의 이미지 · 녹음을 확인한다. 틀리면 HTTPException(422) — 부르는 쪽이 녹음을 지운다."""
        try:
            images = [await asyncio.to_thread(attachments.add, p) for p in body.images]
        except AttachmentError as e:
            raise HTTPException(422, str(e)) from e
        for attachment_id in body.image_ids:
            found = attachments.get(attachment_id)
            if found is None:
                raise HTTPException(422, f"올리지 않은 첨부다: {attachment_id[:40]}")
            if found.get("kind", "image") != "image":
                raise HTTPException(422, f"이미지가 아니다: {found.get('name', '')}")
            images.append(found)
        if len(body.audio_ids) > 1:
            raise HTTPException(422, "녹음은 한 번에 하나만 보낸다")
        audio = []
        for attachment_id in body.audio_ids:
            found = attachments.get(attachment_id)
            if found is None:
                raise HTTPException(422, f"올리지 않은 첨부다: {attachment_id[:40]}")
            if found.get("kind") != "audio":
                raise HTTPException(422, f"녹음이 아니다: {found.get('name', '')}")
            audio.append(found)
        if audio and conv["kind"] == "team" and not mentions_manager(body.text):
            raise HTTPException(422, "녹음은 @매니저 와 함께 보낸다(예: @매니저 회의 정리해 줘)")
        return images, audio

    @app.delete("/conversations/{conversation_id}/messages")
    async def clear_messages(conversation_id: str):
        """대화 비우기(시연 앱 «대화 비우기»). 서버 호스트는 여러 PC 가 같은 대화를 보므로 거절한다."""
        if require_token:
            raise HTTPException(403, "서버 호스트에서는 대화를 비우지 않는다(여러 사람이 같은 대화를 본다)")
        conversation_or_404(conversation_id)
        return {"removed": store.clear_messages(conversation_id)}

    @app.post("/conversations/{conversation_id}/messages")
    async def send_message(conversation_id: str, body: NewMessage, request: Request):
        conv = conversation_or_404(conversation_id)
        preset_or_422(body.preset_id)
        author = account_of(request)
        if body.images and require_token:
            raise HTTPException(403, "서버 호스트는 경로로 첨부하지 않는다. 이미지를 먼저 올린다(POST /uploads)")
        if len(body.images) + len(body.image_ids) > MAX_IMAGES:
            raise HTTPException(422, f"이미지는 한 번에 {MAX_IMAGES}장까지 첨부한다")
        try:
            images, audio = await check_attachments(conv, body)
        except HTTPException:
            for attachment_id in [*body.audio_ids, *body.image_ids]:
                found = attachments.get(attachment_id)
                if found and found.get("kind") == "audio":
                    attachments.remove(attachment_id)   # 거절한 녹음은 서버에 남기지 않는다
            raise


        if conv["kind"] == "team" and not mentions_manager(body.text):
            # 팀 채팅은 사람끼리 대화한다. @매니저로 부를 때만 매니저가 답한다
            message = {"role": "user", "content": body.text}
            if author:
                message["author"] = author
            if images:
                message["images"] = images
            store.add_message(conversation_id, message)

            async def quiet():
                yield 'event: done\ndata: {"type": "done"}\n\n'

            return StreamingResponse(quiet(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

        async def frames():
            turn = orchestrator.run_turn(conversation_id, body.text, body.preset_id, author=author, images=images,
                                         audio=audio)
            try:
                async for event in turn:
                    yield f"event: {event['type']}\ndata: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"
            finally:
                await turn.aclose()  # 연결이 끊겨도 대기 중 승인을 거절로 정리한다

        return StreamingResponse(frames(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})

    @app.post("/attachments/prepare")
    async def prepare_attachment(body: PrepareBody):
        """로컬 호스트: 이 PC 의 이미지를 복사하고 글자를 읽는다. 앱은 그 내용 · 글자를 서버 호스트에 올린다."""
        if require_token:
            raise HTTPException(403, "서버 호스트는 경로로 파일을 열지 않는다")
        try:
            return await asyncio.to_thread(attachments.add, body.path)
        except AttachmentError as e:
            raise HTTPException(422, str(e)) from e

    @app.post("/uploads", status_code=201)
    async def upload_image(body: UploadBody):
        audio = Path(body.name or "").suffix.lower() in AUDIO_EXT
        limit = att_mod.AUDIO_MAX_BYTES if audio else att_mod.MAX_BYTES
        if len(body.data) > limit * 4 // 3 + 8:   # base64 를 풀기 전에 크기부터(풀면 메모리를 크게 쓴다)
            raise HTTPException(413, att_mod.AUDIO_TOO_BIG if audio else "이미지가 너무 크다(15MB까지)")
        await asyncio.to_thread(attachments.sweep_audio)   # 보내지 못하고 남은 녹음 청소
        try:
            data = base64.b64decode(body.data, validate=True)
            return await asyncio.to_thread(attachments.add_bytes, body.name, data, body.text, body.error)
        except (binascii.Error, ValueError) as e:
            raise HTTPException(422, "이미지 내용(base64)을 읽지 못했다") from e
        except AttachmentError as e:
            raise HTTPException(422, str(e)) from e

    @app.get("/uploads/{attachment_id}")
    async def upload(attachment_id: str, request: Request):
        path = attachments.path(attachment_id)
        info = attachments.get(attachment_id) if path else None
        # 이미지 미리보기는 <img>로 그려 헤더 없이 연다. 녹음은 앱(헤더 있음)이 팀 서버에 올릴 때만 내준다
        if path is None or ((info or {}).get("kind") == "audio" and request.headers.get(HEADER) != "1"):
            raise HTTPException(404, "첨부가 없다")
        return FileResponse(path)

    @app.delete("/uploads/{attachment_id}", status_code=204)
    async def delete_upload(attachment_id: str):
        """앱이 팀 서버에 올린 뒤 내 PC 호스트의 녹음 복사본을 지운다."""
        attachments.remove(attachment_id)

    @app.post("/pick")
    async def pick_files(body: PickBody):
        """같은 PC에 Windows 고르기 창을 띄운다(이미지 여러 장 또는 폴더 하나). 취소하면 빈 목록."""
        if body.kind not in ("images", "folder", "audio"):
            raise HTTPException(422, f"모르는 종류: {body.kind}")
        return {"paths": await asyncio.to_thread(picker, body.kind)}

    @app.post("/tools/{agent_id}/{tool_name}")
    async def run_tool(agent_id: str, tool_name: str, body: ToolRun):
        """파일 정리 · 검색 화면용: 대화 없이 도구를 부른다(허용한 도구만)."""
        if (agent_id, tool_name) not in UI_TOOLS:
            raise HTTPException(404, "화면에서 부를 수 없는 도구다")
        found = registry.find_tool(f"{agent_id}__{tool_name}")
        if found is None:
            raise HTTPException(404, "도구가 없다")
        agent, spec = found
        values = effective_settings(agent, presets[DEFAULT_PRESET], store.saved_settings(agent.id))
        missing = missing_required(agent, values)
        if missing:
            labels = [s.label for s in agent.settings if s.key in missing]
            raise HTTPException(422, f"설정 필요: {', '.join(labels)}")
        try:
            kwargs = dict(spec.args_model(**body.args))
        except ValidationError as e:
            raise HTTPException(422, f"잘못된 인자: {e.errors()[0]['msg']}") from e
        func = spec.preview if body.preview else spec.func
        if func is None:
            raise HTTPException(422, "미리보기가 없는 도구다")
        ctx = ToolContext(settings=values, state=orchestrator.state_for(agent.id))
        try:
            out = await asyncio.to_thread(func, ctx, **kwargs)
        except ToolError as e:
            raise HTTPException(422, str(e)) from e
        return {"summary": out.get("summary", ""), "table": out.get("table"), "view": out.get("view")}

    @app.get("/accounts")
    async def accounts():
        return store.list_accounts()

    @app.post("/login")
    async def login(body: Login):
        """데모 로그인. 맞으면 계정과 세션 토큰을 돌려준다. 앱은 id 를 X-Agency-Account 로, 토큰을
        Authorization: Bearer 로 보낸다. 로컬 호스트는 토큰을 요구하지 않고, 서버 호스트는 요구한다."""
        account = store.check_login(body.id.strip(), body.password)
        if account is None:
            raise HTTPException(401, "아이디나 비밀번호가 틀렸다")
        return {**account, "token": store.new_session(account["id"])}

    @app.post("/accounts/local")
    async def local_account():
        """«로컬로 사용하기»(11/09): 이 PC 호스트의 로컬 계정을 만들거나 돌려준다. 앱은 이 계정으로 로그인 없이 들어간다.
        여러 사람이 붙는 서버 호스트(토큰 필요)에서는 열지 않는다."""
        if require_token:
            raise HTTPException(403, "로컬 계정은 이 PC 호스트에서만 쓴다")
        return store.ensure_local_account()

    # --- 로컬 정리 요약(작업 14): 로컬 호스트가 숫자만 만들고, 앱이 로그인 토큰으로 서버 호스트에 올린다 ---

    summary_log = os.environ.get("AGENT_HOST_SUMMARY_LOG") or Path(db_path).parent / "local-summaries.jsonl"
    summary_file = JsonlFile(summary_log, time_key="received")   # 30일이 지난 줄은 지운다(#187)

    def summary_enabled() -> bool:
        return store.get_config("local_summary") != "off"     # 기본은 켬. 설정에서 끈다

    @app.get("/local-summary")
    async def local_summary(since: str | None = None):
        if not summary_enabled():
            return {"enabled": False, "summary": None}
        from fileflow.journal import read_batches   # 파일 정리기 기록(이 PC 의 것)
        rows = []
        if tracer.path.exists():
            for line in tracer.path.read_text(encoding="utf-8").splitlines():
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        batches = [{"at": b.at.isoformat(), "moves": list(b.moves)} for b in read_batches()]
        start = since or (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
        try:
            return {"enabled": True, "summary": build_summary(rows, batches, since=start)}
        except ValueError as e:
            raise HTTPException(422, f"since 가 ISO 시각이 아니다: {e}") from e

    @app.get("/turn-log/setting")
    async def turn_log_setting():
        """처리 기록 보기(10/29 시연용). 켜면 이 호스트를 쓰는 모든 앱이 답마다 처리 기록 줄을 보인다. 기본은 끔."""
        return {"enabled": store.get_config("turn_log") == "on"}

    @app.put("/turn-log/setting")
    async def set_turn_log_setting(body: SummarySetting):
        store.set_config("turn_log", "on" if body.enabled else "off")
        return {"enabled": body.enabled}

    @app.put("/local-summary/setting")
    async def local_summary_setting(body: SummarySetting):
        store.set_config("local_summary", "on" if body.enabled else "off")
        return {"enabled": body.enabled}

    @app.post("/reports/local-summary", status_code=201)
    async def receive_summary(request: Request):
        """서버 호스트가 받는다. 정해진 모양(숫자만)이 아니면 422. 한 줄 = 받은 시각 · 누가 · 요약."""
        me = account_or_401(request)
        try:
            summary = validate_summary(await request.json())
        except (ValueError, json.JSONDecodeError) as e:
            raise HTTPException(422, str(e)) from e
        row = {"received": datetime.now(timezone.utc).isoformat(timespec="seconds"), "account": me, "summary": summary}
        summary_file.append(row)
        return {"ok": True}

    @app.get("/trackers")
    async def trackers():
        ready = configured(env)
        return [{"id": k, "name": v, "hint": TARGET_HINTS.get(k, ""), "ready": ready.get(k, True)}
                for k, v in KINDS.items()]

    @app.get("/trackers/{kind}/targets")
    async def tracker_targets(kind: str):
        """토큰으로 볼 수 있는 연결 대상 목록(지금은 Notion 데이터베이스만). 처음 연결할 때 고르게 한다. {items, message}"""
        if kind != "notion":
            raise HTTPException(404, "목록에서 고르기는 아직 Notion 만 된다")
        if not env.get("NOTION_TOKEN"):
            return {"items": [], "message": "Notion 토큰이 없다: 설정 > 내 PC의 토큰이나 host/.env 에 NOTION_TOKEN 을 넣는다"}
        try:
            items = await asyncio.to_thread(notion_databases, env["NOTION_TOKEN"], tracker_http)
        except TrackerError as e:
            return {"items": [], "message": str(e)}
        message = "" if items else "보이는 데이터베이스가 없다: 노션에서 데이터베이스 ··· > 연결 > 토큰을 만든 통합을 추가한다"
        return {"items": items, "message": message}

    def credentials_view() -> dict:
        """도구별 입력칸과 저장 여부. 비밀값은 내보내지 않고, 주소 · 이메일만 값을 보여 준다."""
        kinds = {}
        for kind, fields in CREDENTIAL_FIELDS.items():
            rows = []
            for f in fields:
                row = {**f, "saved": env.source(f["key"]) != "none", "source": env.source(f["key"])}
                if not f["secret"] and env.get(f["key"]):
                    row["value"] = env[f["key"]]
                rows.append(row)
            kinds[kind] = rows
        return {"writable": env.writable, "kinds": kinds}

    @app.get("/credentials")
    async def get_credentials(request: Request):
        account_or_401(request)
        return credentials_view()

    @app.put("/credentials/{kind}")
    async def put_credentials(kind: str, body: CredentialBody, request: Request):
        """앱 설정에서 넣은 토큰을 저장한다(빈 값은 지운다). 내 PC 호스트만 받는다."""
        account_or_401(request)
        if kind not in CREDENTIAL_FIELDS:
            raise HTTPException(404, f"모르는 작업 도구: {kind}")
        allowed = {f["key"] for f in CREDENTIAL_FIELDS[kind]}
        unknown = [k for k in body.values if k not in allowed]
        if unknown:
            raise HTTPException(422, f"이 도구의 입력칸이 아니다: {', '.join(unknown)}")
        if require_token or not env.writable:
            raise HTTPException(403, "이 호스트에서는 앱으로 토큰을 저장할 수 없다(내 PC 호스트에서 넣거나 host/.env 를 쓴다)")
        try:
            for key, value in body.values.items():
                env.save(key, value)
        except CredentialError as e:
            raise HTTPException(500, str(e)) from e
        return credentials_view()

    @app.post("/projects/{project_id}/connection/check")
    async def check_connection(project_id: str, request: Request):
        """내 작업 도구로 실제 한 번 읽어 본다. 실패하면 이유를 그대로 돌려준다(토큰 값은 담지 않는다)."""
        me = account_or_401(request)
        project = project_or_404(project_id)

        def probe() -> dict:
            tracker = workspace.tracker(project, me)
            tracker.list_items(1)
            return {"ok": True, "message": f"연결됨 · {tracker.where()}"}

        try:
            return await asyncio.to_thread(probe)
        except TrackerError as e:
            return {"ok": False, "message": str(e)}

    # --- 홈 일정 패널: 구성원이 고른 GitHub 저장소의 마일스톤 하나가 원본 ---

    schedule = ScheduleService(store, llm)
    background: set[asyncio.Task] = set()   # 쉬운 제목 채우기 작업이 끝나기 전에 치워지지 않게 붙들어 둔다
    filling: set[str] = set()   # 쉬운 제목을 채우는 중인 저장소. 같은 저장소는 겹쳐 시작하지 않는다
    NO_REPO = "개발자가 GitHub 저장소를 연결하면 일정이 여기에 보입니다."

    def schedule_scope(project_id: str, request: Request) -> tuple[dict, str]:
        """로그인 · 프로젝트 · 구성원 확인. (프로젝트, 내 역할)을 돌려준다."""
        me = account_or_401(request)
        project = project_or_404(project_id)
        if me not in {m["id"] for m in project["members"]}:
            raise HTTPException(403, "이 프로젝트의 구성원이 아니다")
        return project, store.get_account(me)["role"]

    def schedule_tracker(project: dict):
        """쓰는 경로용: 저장소가 없으면 422, 토큰 문제는 502."""
        try:
            tracker = workspace.schedule_tracker(project)
        except TrackerError as e:
            raise HTTPException(502, str(e)) from e
        if tracker is None:
            raise HTTPException(422, NO_REPO)
        return tracker

    async def schedule_write(func, *args):
        try:
            return await asyncio.to_thread(func, *args)
        except TrackerError as e:
            raise HTTPException(502, str(e)) from e

    def schedule_fields(body: ScheduleBody) -> tuple[str, str | None, str]:
        title = body.title.strip()
        if not title:
            raise HTTPException(422, "일정 이름을 적어야 한다")
        if body.due_on and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", body.due_on):
            raise HTTPException(422, "마감일은 YYYY-MM-DD 형식이어야 한다")
        return title, body.due_on or None, body.description

    @app.get("/projects/{project_id}/schedule")
    async def get_schedule(project_id: str, request: Request):
        project, role = schedule_scope(project_id, request)
        seen: list[dict] = []   # 이번에 읽은 열린 할 일. 쉬운 제목을 채울 때 다시 읽지 않으려고 모아 둔다

        def load() -> dict | None:
            tracker = workspace.schedule_tracker(project)
            if tracker is None:
                return None
            read = tracker.milestone_issues

            def record(number: int) -> list[dict]:
                issues = read(number)
                seen.extend(i for i in issues if i["state"] != "closed")
                return issues

            tracker.milestone_issues = record
            return {**schedule.view(tracker, role, today_kst()), "repo": tracker.target}

        try:
            data = await asyncio.to_thread(load)
        except TrackerError as e:
            return {"milestones": [], "plain_pending": False, "message": str(e), "error": True}
        if data is None:
            return {"milestones": [], "plain_pending": False, "message": NO_REPO}
        repo = data.pop("repo")
        if role == "non_dev" and data["plain_pending"] and repo not in filling:
            filling.add(repo)
            task = asyncio.create_task(schedule.fill_plain_titles(repo, seen))
            background.add(task)
            task.add_done_callback(background.discard)
            task.add_done_callback(lambda _, r=repo: filling.discard(r))
        return data

    @app.post("/projects/{project_id}/schedule", status_code=201)
    async def create_schedule(project_id: str, body: ScheduleBody, request: Request):
        project, _ = schedule_scope(project_id, request)
        title, due_on, description = schedule_fields(body)
        tracker = schedule_tracker(project)
        return await schedule_write(tracker.create_milestone, title, due_on, description)

    @app.put("/projects/{project_id}/schedule/{number}")
    async def update_schedule(project_id: str, number: int, body: ScheduleBody, request: Request):
        project, role = schedule_scope(project_id, request)
        title, due_on, description = schedule_fields(body)
        tracker = schedule_tracker(project)

        sent = body.model_fields_set

        def save() -> dict | None:
            new_title = title
            current = None
            if role == "non_dev" or not {"due_on", "description"} <= sent:
                current = next((m for m in tracker.list_milestones() if m["number"] == number), None)
                if current is None:
                    return None
            if role == "non_dev":   # 쉬운 이름만 고친다. 원래 버전 번호는 그대로 남긴다
                # 지금 보이는 쉬운 이름 그대로면 이름은 고치지 않은 것이다(전부 버전 번호인 이름이
                # "v1.2 이름이 아직 없는 일정"처럼 바뀌지 않게 GitHub 이름을 그대로 둔다)
                if title == plain_milestone_name(current["title"], current["description"]):
                    new_title = current["title"]
                else:
                    new_title = restore_prefix(current["title"], title)
            # 보내지 않은 칸은 지금 값을 그대로 둔다(보낸 null은 지우기)
            new_due, new_description = due_on, description
            if "due_on" not in sent:
                new_due = current["due_on"][:10] if current["due_on"] else None
            if "description" not in sent:
                new_description = current["description"]
            return tracker.update_milestone(number, new_title, new_due, new_description)

        saved = await schedule_write(save)
        if saved is None:
            raise HTTPException(404, "그 일정을 찾지 못했다")
        return saved

    @app.get("/projects/{project_id}/schedule/candidates")
    async def schedule_candidates(project_id: str, request: Request):
        project, role = schedule_scope(project_id, request)
        tracker = schedule_tracker(project)
        issues = await schedule_write(tracker.open_issues_without_milestone)
        plain = role == "non_dev"
        return [{"number": i["number"], "title": schedule.plain_title(tracker.target, i) if plain else i["title"]}
                for i in issues]

    @app.post("/projects/{project_id}/schedule/{number}/items")
    async def add_schedule_items(project_id: str, number: int, body: IssueNumbers, request: Request):
        project, _ = schedule_scope(project_id, request)
        tracker = schedule_tracker(project)

        def add() -> None:
            for issue in body.issue_numbers:
                tracker.set_milestone(issue, number)

        await schedule_write(add)
        return {"ok": True}

    @app.post("/projects/{project_id}/schedule/{number}/order/suggest")
    async def suggest_schedule_order(project_id: str, number: int, request: Request):
        project, role = schedule_scope(project_id, request)
        tracker = schedule_tracker(project)
        issues, milestones = await schedule_write(lambda: (tracker.milestone_issues(number), tracker.list_milestones()))
        # GitHub는 위에서 스레드로 읽었다. 이 호출에 남은 것은 LLM 기다림뿐이고, LLM은 이 루프에 묶여 있다
        return await schedule.suggest_order(tracker, number, role, issues=issues, milestones=milestones)

    @app.put("/projects/{project_id}/schedule/{number}/order")
    async def apply_schedule_order(project_id: str, number: int, body: IssueNumbers, request: Request):
        project, _ = schedule_scope(project_id, request)
        tracker = schedule_tracker(project)
        try:
            await asyncio.to_thread(schedule.apply_order, tracker, number, body.issue_numbers)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        except TrackerError as e:
            raise HTTPException(502, str(e)) from e
        return {"ok": True}

    @app.get("/projects")
    async def list_projects(request: Request):
        return store.list_projects(account_or_401(request))

    @app.post("/projects", status_code=201)
    async def create_project(body: ProjectBody, request: Request):
        fields = checked(body, account_or_401(request))
        issue_format = fields.pop("issue_format", None)
        project = store.create_project(**fields, preset_id=DEFAULT_PRESET)
        if issue_format:
            project = store.update_project(project["id"], **fields, issue_format=issue_format)
        return project

    @app.put("/projects/{project_id}")
    async def update_project(project_id: str, body: ProjectBody, request: Request):
        project_or_404(project_id)
        return store.update_project(project_id, **checked(body, account_or_401(request)))

    @app.put("/projects/{project_id}/connection")
    async def set_connection(project_id: str, body: Connection, request: Request):
        """내가 이 프로젝트에서 쓰는 작업 도구(GitHub · Jira · Notion · Confluence · Slack)를 고른다."""
        project_or_404(project_id)
        if body.tracker not in KINDS:
            raise HTTPException(422, f"모르는 작업 도구: {body.tracker}")
        target = "" if body.tracker == "none" else body.target.strip()
        if body.tracker == "notion" and target:
            target = notion_id(target)   # 주소를 통째로 붙여 넣어도 ID 만 남긴다
        if body.tracker == "github" and target and not REPO_PATTERN.match(target):
            raise HTTPException(422, "GitHub 저장소는 owner/name 형식이어야 한다")
        if not store.set_connection(project_id, account_or_401(request), body.tracker, target):
            raise HTTPException(403, "이 프로젝트의 구성원이 아니다")
        return store.get_project(project_id)

    @app.post("/projects/{project_id}/channels", status_code=201)
    async def create_channel(project_id: str, body: NewChannel):
        project_or_404(project_id)
        name = body.name.strip().lstrip("#").strip()
        if not name or len(name) > 20:
            raise HTTPException(422, "채널 이름은 1~20자여야 한다")
        try:
            return store.create_channel(project_id, name, preset_or_422(body.preset_id))
        except ValueError as e:
            raise HTTPException(409, str(e)) from e

    @app.post("/approvals/{approval_id}")
    async def decide(approval_id: str, body: Decision):
        if not approvals.resolve(approval_id, body.approve, note=body.note):
            raise HTTPException(404, "대기 중인 승인이 없다")
        return {"ok": True}

    return app
