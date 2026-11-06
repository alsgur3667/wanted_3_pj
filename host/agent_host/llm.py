"""LLM 어댑터.

오케스트레이터는 `stream()`만 안다: 글자 조각(str)을 흘리다가 마지막에 `TurnEnd` 하나.
OpenAI든 4090의 vLLM이든(같은 OpenAI 호환 API) 이 모양만 지키면 바꿔 끼울 수 있다.
테스트는 `FakeLLM`으로 OpenAI 없이 돈다.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str  # LLM이 준 원문 JSON. 깨져 있을 수 있어 파싱은 오케스트레이터가 한다


@dataclass(frozen=True)
class TurnEnd:
    text: str
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: dict | None = None  # {"prompt_tokens", "completion_tokens"}. 서버가 알려 주지 않으면 None


class LLMError(Exception):
    def __init__(self, message: str, retryable: bool):
        super().__init__(message)
        self.retryable = retryable


class LLM(Protocol):
    # meta: 이 호출이 누구의 어떤 일인지(client · account · role · task · conversation). 서버 게이트웨이가 기록한다
    def stream(self, messages: list[dict], tools: list[dict],
               meta: dict | None = None) -> AsyncIterator[str | TurnEnd]: ...


META_HEADERS = {"client": "X-Agency-Client", "account": "X-Agency-Account", "role": "X-Agency-Role",
                "task": "X-Agency-Task", "conversation": "X-Agency-Conversation"}


def agency_headers(meta: dict | None) -> dict[str, str]:
    """meta → HTTP 헤더. 빈 값은 빼고, 헤더에 못 넣는 글자(한글 · /)는 퍼센트로 바꾼다(게이트웨이가 되돌림)."""
    from urllib.parse import quote

    return {h: quote(str(meta[k]), safe="-_.") for k, h in META_HEADERS.items() if meta and meta.get(k)}


class FakeLLM:
    """대본대로 답하는 가짜 LLM. 호출마다 다음 `TurnEnd`를 꺼낸다."""

    def __init__(self, script: list[TurnEnd]):
        self.script = list(script)
        self.calls: list[tuple[list[dict], list[dict]]] = []
        self.metas: list[dict | None] = []

    async def stream(self, messages, tools, meta=None):
        self.calls.append((list(messages), list(tools)))
        self.metas.append(meta)
        turn = self.script.pop(0)
        for i in range(0, len(turn.text), 2):
            yield turn.text[i : i + 2]
        yield turn


OPENAI_URL = "https://api.openai.com/v1"
REPEAT_BLOCK, REPEAT_TIMES = 200, 3
STOPPED_REPEAT = "\n\n(같은 말이 반복돼 답을 멈췄어요)"


def repeating(text: str, block: int = REPEAT_BLOCK, times: int = REPEAT_TIMES) -> bool:
    """답 끝의 덩어리(block 글자)가 앞에서 times 번 이상 나왔나 — 모델이 같은 말을 되풀이하는 상태(11/02 시연:
    서버 Qwen 이 «결론 · 선택지»를 14,333토큰 · 122초 반복). 짧은 답은 보지 않는다.
    덩어리는 200자: 80자일 때 할 일 링크 목록의 같은 앞부분(«장소: 현우의 GitHub 저장소 (https://…/issues/»)을
    되풀이로 잘못 보고 회의 정리 답을 끊었다(11/02 시연 8번). 200자면 줄마다 다른 번호 · 내용이 들어간다."""
    if len(text) < block * 2:
        return False
    tail, found, start = text[-block:], 0, 0
    while (at := text.find(tail, start)) != -1:   # 겹쳐서도 센다(되풀이 한 바퀴가 block 보다 짧을 수 있다)
        found += 1
        if found >= times:
            return True
        start = at + 1
    return False


class OpenAILLM:
    def __init__(self, api_key: str | None, model: str | None, base_url: str | None = None,
                 reasoning_effort: str | None = None, max_tokens: int | None = None):
        self.api_key = api_key
        # 한 번 답의 길이 상한(토큰). 서버 모델은 없으면 문맥 끝(16,384)까지 이어 써서 둔다. 없으면 보내지 않는다
        self.max_tokens = max_tokens
        self.model = model
        self.base_url = base_url or None   # 빈 글(«OPENAI_BASE_URL=»)도 «주소 없음» = OpenAI
        # 추론 모델의 추론 강도(none · low …). gpt-5.6-luna 는 도구를 쓰려면 none 이어야 한다. 없으면 보내지 않는다(vLLM)
        self.reasoning_effort = reasoning_effort
        self._client = None

    @property
    def label(self) -> str:
        """오류 문구에 쓸 연결 대상 — base_url이 있으면 OpenAI가 아니라 그 서버다."""
        if not self.base_url:
            return "OpenAI"
        from urllib.parse import urlsplit

        return f"모델 서버({urlsplit(self.base_url).netloc})"

    async def stream(self, messages, tools, meta=None):
        if not self.api_key or not self.model:
            raise LLMError("host/.env에 OPENAI_API_KEY와 OPENAI_MODEL을 넣어 주세요", retryable=False)

        import openai

        if self._client is None:
            # 주소를 늘 넘긴다. None 이면 라이브러리가 환경 변수 OPENAI_BASE_URL 을 읽는데, 빈 값이면 빈 주소로 보내
            # «Connection error»가 났다(11/02)
            self._client = openai.AsyncOpenAI(api_key=self.api_key, base_url=self.base_url or OPENAI_URL)
        # 마지막 조각에 토큰 사용량을 함께 받는다(처리 기록 · 10/29). vLLM · OpenAI 모두 받는다
        kwargs = {"model": self.model, "messages": messages, "stream": True, "stream_options": {"include_usage": True}}
        if tools:
            kwargs["tools"] = tools
            # 오케스트레이터가 «이번 호출은 도구를 꼭 불러라»를 meta 로 넘긴다(통역 · 진행 답변 첫 호출). 헤더로는 보내지 않는다
            if meta and meta.get("tool_choice"):
                kwargs["tool_choice"] = meta["tool_choice"]
        if self.reasoning_effort:
            kwargs["reasoning_effort"] = self.reasoning_effort
        if self.max_tokens:
            kwargs["max_tokens"] = self.max_tokens
        if headers := agency_headers(meta):
            kwargs["extra_headers"] = headers

        text: list[str] = []
        calls: dict[int, dict] = {}
        usage = None
        stream = None
        try:
            stream = await self._client.chat.completions.create(**kwargs)
            async for chunk in stream:
                if getattr(chunk, "usage", None):
                    usage = {"prompt_tokens": chunk.usage.prompt_tokens, "completion_tokens": chunk.usage.completion_tokens}
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta
                if delta.content:
                    text.append(delta.content)
                    yield delta.content
                    # 같은 말을 되풀이하면 끊는다. 연결을 닫아 서버(vLLM)도 생성을 멈춘다
                    if len(text) % 8 == 0 and repeating("".join(text)):
                        await stream.close()
                        text.append(STOPPED_REPEAT)
                        yield STOPPED_REPEAT
                        break
                for part in delta.tool_calls or []:
                    # 도구 호출은 index별로 조각나 온다: 처음에 id·이름, 이어서 arguments 조각
                    call = calls.setdefault(part.index, {"id": "", "name": "", "arguments": ""})
                    if part.id:
                        call["id"] = part.id
                    if part.function and part.function.name:
                        call["name"] += part.function.name
                    if part.function and part.function.arguments:
                        call["arguments"] += part.function.arguments
        except (openai.AuthenticationError, openai.PermissionDeniedError, openai.NotFoundError) as e:
            raise LLMError(f"{self.label} 설정 오류: {e}", retryable=False) from e
        except openai.BadRequestError as e:
            raise LLMError(f"{self.label} 요청 오류: {e}", retryable=False) from e
        except (openai.RateLimitError, openai.APIConnectionError, openai.APITimeoutError) as e:
            hint = " — 서버 모델이나 SSH 터널이 꺼져 있는지 확인해 주세요" if self.base_url else ""
            raise LLMError(f"{self.label}에 연결할 수 없다{hint}: {e}", retryable=True) from e
        except openai.APIStatusError as e:
            raise LLMError(f"{self.label} 오류 ({e.status_code})", retryable=e.status_code >= 500) from e
        finally:
            # 앱이 «답 멈추기»로 끊어 이 생성기가 닫혀도 서버 연결을 바로 닫는다(게이트웨이 · vLLM 생성도 멈춘다)
            if stream is not None:
                try:
                    await stream.close()
                except Exception:  # noqa: BLE001 — 닫다가 난 오류가 원래 오류를 덮지 않게
                    pass

        yield TurnEnd(
            "".join(text),
            [ToolCall(c["id"], c["name"], c["arguments"]) for _, c in sorted(calls.items())],
            usage,
        )


# ---------- 모델 전환(PRD REQ-07, 11/02) ----------
# 기본은 팀 서버 모델, 서버가 안 되면 GPT(기획). 앱 «모델 관리»의 드롭다운과 demo-host.bat 이 고른다.
# 앱에서 고른 값은 호스트가 저장해 다음 실행에도 쓴다. LLM_DEFAULT 는 고른 적이 없을 때의 시작 값이고,
# LLM_FORCE(demo-host.bat 인자)만 저장한 값보다 앞선다.

SERVER_MODEL = "cyankiwi/Qwen3-VL-8B-Instruct-AWQ-4bit"
# 서버 모델 한 번 답의 상한. 7분 회의 정리(도구 인자)가 약 1,300토큰이라 넉넉히 둔다. 넘치면 답이 잘린다
SERVER_MAX_TOKENS = 3072
GPT_MODEL = "gpt-5.6-luna"
CHOICES = {"cli": "내 Claude CLI", "server": "서버 모델", "gpt": "GPT", "auto": "자동(되는 모델을 차례로)"}
AUTO_ORDER = ("cli", "server", "gpt")   # 돈이 드는 GPT 는 키를 넣었을 때만 끼어들고, 맨 뒤다


def models_from_env(env, which=lambda _: None) -> tuple[dict, str] | None:
    """LLM_SERVER_* · LLM_GPT_* · 내 PC CLI 로 모델 목록을 만든다. 하나도 없으면 None(예전처럼 OPENAI_* 한 벌).
    which 는 실행 파일 찾기. 기본값은 찾지 않아 측정 스크립트 · 시험이 PC 에 깔린 CLI 에 영향받지 않는다. __main__ 만 넘긴다."""
    from agent_host.cli_llm import cli_from_env

    cli = cli_from_env(env, which)
    server_url = (env.get("LLM_SERVER_BASE_URL") or "").strip()
    gpt_key = (env.get("LLM_GPT_API_KEY") or "").strip()
    if not server_url and not gpt_key and cli is None:
        return None
    # 예전 OPENAI_* 한 벌만 있는 PC: CLI 가 깔려 있어도 잘 되던 모델을 잃지 않게 목록에 넣고 기본으로 둔다
    old_key, old_model = (env.get("OPENAI_API_KEY") or "").strip(), (env.get("OPENAI_MODEL") or "").strip()
    old = None
    if not server_url and not gpt_key and old_key and old_model:
        old = "server" if (env.get("OPENAI_BASE_URL") or "").strip() else "gpt"
    models: dict = {}
    if cli is not None:
        models["cli"] = cli
    if server_url:
        models["server"] = OpenAILLM(env.get("LLM_SERVER_API_KEY") or "EMPTY", env.get("LLM_SERVER_MODEL") or SERVER_MODEL,
                                     server_url, max_tokens=int(env.get("LLM_SERVER_MAX_TOKENS") or SERVER_MAX_TOKENS))
    if gpt_key:
        models["gpt"] = OpenAILLM(gpt_key, env.get("LLM_GPT_MODEL") or GPT_MODEL, env.get("LLM_GPT_BASE_URL") or None,
                                  env.get("LLM_GPT_REASONING_EFFORT") or "none")
    if old:
        models[old] = OpenAILLM(old_key, old_model, env.get("OPENAI_BASE_URL") or None, env.get("OPENAI_REASONING_EFFORT") or None)
    default = (env.get("LLM_FORCE") or env.get("LLM_DEFAULT") or old or "").strip()
    if not default:
        default = "cli" if cli is not None and cli.logged_in() else next(
            (k for k in ("server", "gpt", "cli") if k in models))
    return models, default


class SwitchLLM:
    """모델 여러 벌(cli · server · gpt)을 들고 고른 것을 부른다. auto 는 AUTO_ORDER 차례로, 첫 조각 전에 연결 실패(다시 해 볼 만한 오류)면 다음 것.
    답이 일부라도 나간 뒤에는 바꾸지 않는다(두 답이 섞인다). 설정 오류도 바꾸지 않는다(고칠 일을 숨기지 않게).
    model · base_url · api_key 같은 속성은 지금 고른 모델(auto 면 서버)의 것을 돌려준다 — 상태 확인이 그대로 쓴다."""

    def __init__(self, models: dict, choice: str):
        self.models = dict(models)
        self.used: str | None = None    # 마지막으로 답한 모델(cli · server · gpt)
        self.choice = choice if self._ok(choice) else next(iter(self.models))

    def _ok(self, choice: str) -> bool:
        return choice in self.models or (choice == "auto" and len(self.models) >= 2)

    def set_choice(self, choice: str) -> None:
        if not self._ok(choice):
            raise ValueError(f"고를 수 없는 모델: {choice}")
        self.choice = choice

    def options(self) -> list[dict]:
        from urllib.parse import urlsplit

        out = [{"id": k, "label": CHOICES[k], "model": m.model,
                "where": getattr(m, "where", None) or urlsplit(getattr(m, "base_url", None) or OPENAI_URL).netloc}
               for k, m in self.models.items() if k in CHOICES]
        if self._ok("auto"):
            out.append({"id": "auto", "label": CHOICES["auto"], "model": None, "where": None})
        return out

    def _order(self) -> list[str]:
        return [k for k in AUTO_ORDER if k in self.models] if self.choice == "auto" else [self.choice]

    def __getattr__(self, name):
        if name in ("models", "choice", "used"):
            raise AttributeError(name)
        return getattr(self.models[self._order()[0]], name)

    async def stream(self, messages, tools, meta=None):
        order = self._order()
        for i, name in enumerate(order):
            started = False
            try:
                async for part in self.models[name].stream(messages, tools, meta=meta):
                    started = True
                    yield part
            except LLMError as e:
                if started or not e.retryable or i == len(order) - 1:
                    raise
                continue
            self.used = name
            return
