"""임베딩 연결: 글을 벡터로 바꿔 «비슷한 이슈 찾기»에 쓴다(KURE-v1, 팀 서버 vLLM · OpenAI 형식 /embeddings).

낱말 겹침은 «결제 완료 화면에서 주문 번호가 안 보여요»(버그)를 디자인 이슈 «결제 완료 화면 디자인 개선»과
같은 일로 봤다(서버 모델 요청 정리 3/6, 10/28). 뜻으로 비교하고 기준값 아래는 비슷하다고 보지 않는다(#151).
서버가 꺼져 있으면 EmbedUnavailable — 찾기는 낱말 겹침으로 돌아간다(trackers.py).
"""

from __future__ import annotations

import math

import httpx

MODEL = "nlpai-lab/KURE-v1"
SIMILAR_MIN = 0.70   # 이슈 제목과의 유사도가 이 값 이상이면 비슷한 항목. 18개 중 17개 맞음(docs/tests/results/2026-10-29-0947-similar-calibrate.md)
SEARCH_MIN = 0.82    # 검색 도구: 짧은 검색어와 이슈 제목의 유사도가 이 값 이상이면 낱말 결과에 더한다. 16개 중 15개(docs/tests/results/2026-10-29-1023-search-calibrate.md)
CACHE_MAX = 2000     # 바꿔 둔 글 수. 넘으면 비우고 다시 쌓는다


class EmbedUnavailable(Exception):
    """임베딩 서버에 닿지 못했거나 오류를 돌려줬다."""


class Embedder:
    def __init__(self, base_url: str, model: str = MODEL, http: httpx.Client | None = None, api_key: str = "",
                 min_score: float = SIMILAR_MIN, search_min: float = SEARCH_MIN):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.min_score = min_score
        self.search_min = search_min
        self._http = http or httpx.Client(timeout=10)
        self._headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._cache: dict[str, list[float]] = {}

    def embed(self, texts: list[str]) -> list[list[float]]:
        """글마다 벡터. 한 번 바꾼 글은 다시 보내지 않는다(턴마다 최근 이슈 제목을 다시 쓰므로)."""
        todo = [t for t in dict.fromkeys(texts) if t not in self._cache]
        if todo:
            if len(self._cache) + len(todo) > CACHE_MAX:
                self._cache.clear()
            try:
                r = self._http.post(f"{self.base_url}/embeddings", headers=self._headers,
                                    json={"model": self.model, "input": todo})
                r.raise_for_status()
                rows = sorted(r.json()["data"], key=lambda d: d["index"])
            except (httpx.HTTPError, KeyError, ValueError) as e:
                raise EmbedUnavailable(f"임베딩 서버({self.base_url}): {e}") from e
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
                    min_score=_number(env.get("EMBED_SIMILAR_MIN"), SIMILAR_MIN),
                    search_min=_number(env.get("EMBED_SEARCH_MIN"), SEARCH_MIN))


def _number(value, default: float) -> float:
    try:
        return float(value) if value else default
    except ValueError:
        return default
