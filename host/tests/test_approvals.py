"""승인 대기."""

from __future__ import annotations

import pytest

from agent_host.approvals import ApprovalBroker

pytestmark = pytest.mark.anyio


async def test_승인하면_future가_True():
    broker = ApprovalBroker()
    approval_id, future = broker.open("c1")
    assert broker.resolve(approval_id, True) is True
    assert await future is True


async def test_두_번째_결정과_모르는_id는_무시():
    broker = ApprovalBroker()
    approval_id, future = broker.open("c1")
    broker.resolve(approval_id, False)
    assert broker.resolve(approval_id, True) is False
    assert broker.resolve("없음", True) is False
    assert await future is False


async def test_deny_all은_아직_안_정한_것만_거절():
    broker = ApprovalBroker()
    a, fa = broker.open("c1")
    b, fb = broker.open("c2")
    broker.resolve(a, True)
    broker.deny_all([a, b])
    assert await fa is True and await fb is False
