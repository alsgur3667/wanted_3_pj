"""기록에 남기기 전에 키 · 토큰 · 비밀번호 모양을 «[가림]»으로 바꾼다(#188).

게이트웨이(server/gateway/app.py SECRET · mask)와 같은 규칙이다. 두 쪽은 따로 배포되므로 규칙을 바꿀 때 둘 다 고친다.
"""

from __future__ import annotations

import re

# 기록에 남으면 안 되는 꼴: GitHub · Slack · OpenAI · AWS 키, Bearer, JSON 의 "password": "…", password= · api_key= 뒤의 값
SECRET = re.compile(
    r"(ghp_|gho_|github_pat_)[A-Za-z0-9_]{10,}|xox[abprs]-[A-Za-z0-9-]{6,}|xapp-[A-Za-z0-9-]{6,}"
    r"|sk-[A-Za-z0-9_-]{16,}|AKIA[0-9A-Z]{16}|(?i:bearer)\s+[A-Za-z0-9._-]{12,}"
    r"|\"(?i:password|passwd|pwd|token|secret|api[_-]?key)\"\s*:\s*\"[^\"]*\""
    r"|(?i:(password|passwd|pwd|token|secret|api[_-]?key)\s*[=:]\s*)\S+")


def mask(text: str, limit: int) -> str:
    return SECRET.sub("[가림]", text or "")[:limit]
