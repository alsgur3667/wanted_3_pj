"""승인 대기.

오케스트레이터는 승인 카드를 보낸 뒤 future를 기다린다. 사용자의 결정은 다른 HTTP
요청(`POST /approvals/{id}`)으로 들어와 그 future를 채운다. 한 번 정해진 승인은
다시 바꿀 수 없다 — 같은 승인이 두 번 오면 두 번째는 무시한다.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Iterable


class ApprovalBroker:
    def __init__(self):
        self._pending: dict[str, asyncio.Future[bool]] = {}

    def open(self, call_id: str) -> tuple[str, asyncio.Future[bool]]:
        approval_id = uuid.uuid4().hex[:12]
        future = asyncio.get_running_loop().create_future()
        self._pending[approval_id] = future
        return approval_id, future

    def resolve(self, approval_id: str, approve: bool) -> bool:
        future = self._pending.pop(approval_id, None)
        if future is None or future.done():
            return False
        # 결정은 다른 요청(다른 스레드일 수 있다)에서 온다. future는 자기 루프에서 채운다
        future.get_loop().call_soon_threadsafe(_set, future, approve)
        return True

    def deny_all(self, approval_ids: Iterable[str]) -> None:
        for approval_id in approval_ids:
            self.resolve(approval_id, False)


def _set(future: asyncio.Future[bool], value: bool) -> None:
    if not future.done():
        future.set_result(value)
