"""임베딩 연결: 글을 벡터로 바꿔 «비슷한 이슈 찾기»에 쓴다(KURE-v1, 팀 서버 vLLM · OpenAI 형식 /embeddings).

낱말 겹침은 낱말이 다른 같은 뜻(«사진을 크게» · «이미지 확대»)을 놓친다. 임베딩으로 찾은 것을 낱말 겹침 결과에 더해
승인 카드 · 되묻기에 보일 비슷한 이슈를 고른다. 같은 일인지는 사람이 카드에서 정한다 — 점수로는 가를 수 없었다(#151).
서버가 꺼져 있으면 EmbedUnavailable — 찾기는 낱말 겹침으로 돌아간다(trackers.py).
"""

from __future__ import annotations

import math
import time

import httpx

MODEL = "nlpai-lab/KURE-v1"
SIMILAR_MIN = 0.70   # 이슈 제목과의 유사도가 이 값 이상이면 비슷한 항목. 18개 중 17개 맞음(docs/tests/results/2026-10-29-0947-similar-calibrate.md)
CACHE_MAX = 2000     # 바꿔 둔 글 수. 넘으면 비우고 다시 쌓는다


class EmbedUnavailable(Exception):
    """임베딩 서버에 닿지 못했거나 오류를 돌려줬다."""


class Embedder:
    def __init__(self, base_url: str, model: str = MODEL, http: httpx.Client | None = None, api_key: str = "",
                 min_score: float = SIMILAR_MIN):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.min_score = min_score
        self._http = http or httpx.Client(timeout=10)
        self._headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._cache: dict[str, list[float]] = {}
        self.log = None   # 호출 기록(call_log.ServiceLog, #187). 서버에 보낸 때만 한 줄(캐시에서 꺼낸 때는 호출이 없다)

    def embed(self, texts: list[str]) -> list[list[float]]:
        """글마다 벡터. 한 번 바꾼 글은 다시 보내지 않는다(턴마다 최근 이슈 제목을 다시 쓰므로)."""
        todo = [t for t in dict.fromkeys(texts) if t not in self._cache]
        if todo:
            if len(self._cache) + len(todo) > CACHE_MAX:
                self._cache.clear()
            started, tokens = time.perf_counter(), None
            try:
                r = self._http.post(f"{self.base_url}/embeddings", headers=self._headers,
                                    json={"model": self.model, "input": todo})
                r.raise_for_status()
                body = r.json()
                rows = sorted(body["data"], key=lambda d: d["index"])
                tokens = (body.get("usage") or {}).get("prompt_tokens")
            except (httpx.HTTPError, KeyError, ValueError) as e:
                if self.log:
                    self.log.record("embeddings", self.model, "embed", started, error=str(e) or type(e).__name__,
                                    prompt_head=todo[0])
                raise EmbedUnavailable(f"임베딩 서버({self.base_url}): {e}") from e
            if self.log:
                self.log.record("embeddings", self.model, "embed", started, prompt_tokens=tokens, prompt_head=todo[0])
            self._cache.update(zip(todo, (row["embedding"] for row in rows)))
        return [self._cache[t] for t in texts]


def cosine(a: list[float], b: list[float]) -> float:
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return sum(x * y for x, y in zip(a, b)) / (na * nb) if na and nb else 0.0


def embedder_from_env(env) -> Embedder | None:
    """호스트 설정: EMBED_BASE_URL 이 있으면 그 서버를 쓴다(내 PC 는 `python server/ops.py tunnel embed` 뒤 8220)."""
    base = (env.get("EMBED_BASE_URL") or "").strip()
    if not base:
        return None
    return Embedder(base, env.get("EMBED_MODEL") or MODEL, api_key=env.get("EMBED_API_KEY") or "",
                    min_score=_number(env.get("EMBED_SIMILAR_MIN"), SIMILAR_MIN))


def _number(value, default: float) -> float:
    try:
        return float(value) if value else default
    except ValueError:
        return default
