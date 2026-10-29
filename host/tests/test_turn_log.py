"""처리 기록(10/29 시연용): 요청 하나에 어느 직원 · 단계가 맡았는지, 모델을 몇 번 부르고 토큰을 얼마나 썼는지, 어떤 도구를 불렀는지.

호스트는 턴이 끝날 때마다 turn_log 이벤트를 보내고 대화에 남긴다. 앱은 설정 «처리 기록 보기»를 켰을 때만 보인다.
"""

from __future__ import annotations

import pytest

from agent_host.llm import ToolCall, TurnEnd
from tests.test_api import H
from tests.test_flow_orchestrator import collect, make, route, store, conv  # noqa: F401  (fixture)
from tests.test_session import client


pytestmark = pytest.mark.anyio


def used(text, calls=(), p=0, c=0):
    return TurnEnd(text, list(calls), usage={"prompt_tokens": p, "completion_tokens": c})


async def test_턴이_끝나면_직원_단계_모델_호출_토큰_도구를_기록한다(store, conv):
    look = ToolCall("c1", "tracker__search_tasks", '{"query":"쿠폰"}')
    orch, _ = make(store, [
        TurnEnd('{"intent": "change", "confidence": 0.9, "reason": "결정 변경"}', [], usage={"prompt_tokens": 300, "completion_tokens": 20}),
        used("", [look], p=1000, c=30),
        used("정한 이유는 이래요", p=1200, c=80),
    ])
    store.set_config("turn_log", "on")
    events = await collect(orch.run_turn(conv, "쿠폰 여러 장 쓰게 해 주세요", "non_dev"))
    log = next(e for e in events if e["type"] == "turn_log")
    assert events[-1] == {"type": "done"} and events.index(log) == len(events) - 2
    assert log["staff"] == "통역 담당" and log["node"] == "change" and log["label"].startswith("change@")
    assert log["intent"] == "change" and log["confidence"] == 0.9 and log["reason"] == "결정 변경"
    assert log["llm_calls"] == 3 and log["prompt_tokens"] == 2500 and log["completion_tokens"] == 130
    assert log["tools"] == ["이슈 찾기"] and log["ms"] >= 0
    # 모델 호출마다 무엇을 했는지 · 토큰 · 요청한 도구(10/29 민혁: 로그마다 뭐 호출했는지)
    steps = log["steps"]
    assert [s["what"] for s in steps] == ["의도 분류", "지시문 받고 첫 답", "도구 결과 읽고 답"]
    assert [(s["prompt_tokens"], s["completion_tokens"]) for s in steps] == [(300, 20), (1000, 30), (1200, 80)]
    assert [s["tools"] for s in steps] == [[], ["이슈 찾기"], []] and all(s["ms"] >= 0 for s in steps)
    saved = [m for m in store.messages(conv) if m["role"] == "turn_log"]
    assert len(saved) == 1 and saved[0]["llm_calls"] == 3


async def test_토큰을_모르면_비우고_기록은_다음_턴_모델에게_가지_않는다(store, conv):
    orch, llm = make(store, [route("chat"), TurnEnd("안녕하세요", []), route("chat"), TurnEnd("네", [])])
    store.set_config("turn_log", "on")
    events = await collect(orch.run_turn(conv, "안녕", "non_dev"))
    log = next(e for e in events if e["type"] == "turn_log")
    assert log["staff"] == "창구" and log["llm_calls"] == 2 and log["prompt_tokens"] is None
    await collect(orch.run_turn(conv, "또 안녕", "non_dev"))
    for messages, _ in llm.calls:
        assert all(m.get("role") != "turn_log" for m in messages)


def test_처리_기록_보기는_호스트_설정이고_기본은_끔(tmp_path, monkeypatch):
    c = client(tmp_path, monkeypatch)
    head = {**H, "X-Agency-Account": "jisoo"}
    assert c.get("/turn-log/setting", headers=head).json() == {"enabled": False}
    assert c.put("/turn-log/setting", headers=head, json={"enabled": True}).json() == {"enabled": True}
    assert c.get("/turn-log/setting", headers=head).json() == {"enabled": True}


async def test_설정이_꺼져_있으면_기록을_보내지도_남기지도_않는다(store, conv):
    orch, _ = make(store, [route("chat"), TurnEnd("안녕하세요", [])])
    events = await collect(orch.run_turn(conv, "안녕", "non_dev"))
    assert not any(e["type"] == "turn_log" for e in events)
    assert not any(m["role"] == "turn_log" for m in store.messages(conv))
