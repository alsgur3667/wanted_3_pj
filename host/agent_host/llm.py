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


class OpenAILLM:
    def __init__(self, api_key: str | None, model: str | None, base_url: str | None = None,
                 reasoning_effort: str | None = None):
        self.api_key = api_key
        self.model = model
        self.base_url = base_url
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
            self._client = openai.AsyncOpenAI(api_key=self.api_key, base_url=self.base_url)
        # 마지막 조각에 토큰 사용량을 함께 받는다(처리 기록 · 10/29). vLLM · OpenAI 모두 받는다
        kwargs = {"model": self.model, "messages": messages, "stream": True, "stream_options": {"include_usage": True}}
        if tools:
            kwargs["tools"] = tools
            # 오케스트레이터가 «이번 호출은 도구를 꼭 불러라»를 meta 로 넘긴다(통역 · 진행 답변 첫 호출). 헤더로는 보내지 않는다
            if meta and meta.get("tool_choice"):
                kwargs["tool_choice"] = meta["tool_choice"]
        if self.reasoning_effort:
            kwargs["reasoning_effort"] = self.reasoning_effort
        if headers := agency_headers(meta):
            kwargs["extra_headers"] = headers

        text: list[str] = []
        calls: dict[int, dict] = {}
        usage = None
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

        yield TurnEnd(
            "".join(text),
            [ToolCall(c["id"], c["name"], c["arguments"]) for _, c in sorted(calls.items())],
            usage,
        )
