"""임베딩 연결: OpenAI 형식 /embeddings 로 보내고, 같은 글은 다시 보내지 않고, 서버가 꺼지면 EmbedUnavailable."""

from __future__ import annotations

import json

import httpx
import pytest

from agent_host.embed import SEARCH_MIN, EmbedUnavailable, Embedder, cosine, embedder_from_env


def _client(handler) -> httpx.Client:
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_임베딩은_OpenAI_형식으로_보내고_글_순서대로_벡터를_돌려준다():
    sent = []

    def handler(request):
        body = json.loads(request.content)
        sent.append((str(request.url), body))
        # 서버가 index 순서를 섞어 보내도 글 순서대로 맞춘다
        data = [{"index": i, "embedding": [float(len(t)), 1.0]} for i, t in enumerate(body["input"])]
        return httpx.Response(200, json={"data": list(reversed(data))})

    e = Embedder("http://embed/v1/", "nlpai-lab/KURE-v1", http=_client(handler))
    assert e.embed(["쿠폰", "결제 화면"]) == [[2.0, 1.0], [5.0, 1.0]]
    assert sent == [("http://embed/v1/embeddings", {"model": "nlpai-lab/KURE-v1", "input": ["쿠폰", "결제 화면"]})]


def test_한_번_바꾼_글은_다시_보내지_않는다():
    """비슷한 이슈 찾기는 턴마다 최근 이슈 100개 제목을 쓴다. 바뀐 글만 보내야 느려지지 않는다."""
    sent = []

    def handler(request):
        texts = json.loads(request.content)["input"]
        sent.append(texts)
        return httpx.Response(200, json={"data": [{"index": i, "embedding": [1.0]} for i in range(len(texts))]})

    e = Embedder("http://embed/v1", "m", http=_client(handler))
    e.embed(["가", "나"])
    e.embed(["나", "다", "다"])
    e.embed(["가"])
    assert sent == [["가", "나"], ["다"]]


@pytest.mark.parametrize("answer", [httpx.ConnectError("refused"), httpx.Response(503), httpx.Response(500)])
def test_서버가_꺼지거나_오류면_EmbedUnavailable(answer):
    def handler(request):
        if isinstance(answer, Exception):
            raise answer
        return answer

    with pytest.raises(EmbedUnavailable):
        Embedder("http://embed/v1", "m", http=_client(handler)).embed(["쿠폰"])


def test_코사인_유사도():
    assert cosine([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)
    assert cosine([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)
    assert cosine([0.0, 0.0], [1.0, 0.0]) == 0.0


def test_설정이_없으면_임베딩을_쓰지_않는다():
    assert embedder_from_env({}) is None
    assert embedder_from_env({"EMBED_BASE_URL": "  "}) is None


def test_검색_도구_기준값은_따로_정한다():
    e = embedder_from_env({"EMBED_BASE_URL": "http://x/v1", "EMBED_SEARCH_MIN": "0.6"})
    assert (e.min_score, e.search_min) == (0.70, 0.6)
    assert embedder_from_env({"EMBED_BASE_URL": "http://x/v1"}).search_min == SEARCH_MIN


def test_설정으로_주소_모델_기준값을_정한다():
    e = embedder_from_env({"EMBED_BASE_URL": "http://127.0.0.1:8220/v1", "EMBED_SIMILAR_MIN": "0.75"})
    assert (e.base_url, e.model, e.min_score) == ("http://127.0.0.1:8220/v1", "nlpai-lab/KURE-v1", 0.75)
    assert embedder_from_env({"EMBED_BASE_URL": "http://x/v1", "EMBED_SIMILAR_MIN": "abc"}).min_score == 0.70   # docs/tests/results/2026-10-29-0947-similar-calibrate.md
