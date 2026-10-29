"""비슷한 이슈 기준값 정하기: 기준값마다 틀린 쌍(놓침 · 잘못 짝지음)을 세고, 가장 적게 틀린 범위의 가운데를 고른다."""

from __future__ import annotations

from calibrate_similar import best, sweep, to_md, word_and

SCORES = {
    "bug": {"#4": 0.60, "#6": 0.53},
    "design": {"#4": 0.71, "#6": 0.60},
    "coupon": {"#8": 0.96, "#2": 0.68},
}
TRUTH = {"bug": set(), "design": {"#4"}, "coupon": {"#8"}}


def test_기준값마다_놓친_쌍과_잘못_짝지은_쌍을_센다():
    rows = {r["min"]: r for r in sweep(SCORES, TRUTH, [0.55, 0.65, 0.70, 0.75])}
    assert (rows[0.55]["missed"], rows[0.55]["wrong"]) == (0, 3)
    assert rows[0.55]["wrong_pairs"] == ["bug→#4", "design→#6", "coupon→#2"]
    assert (rows[0.65]["missed"], rows[0.65]["wrong"]) == (0, 1)    # coupon→#2(0.68)
    assert (rows[0.70]["missed"], rows[0.70]["wrong"]) == (0, 0)
    assert (rows[0.75]["missed"], rows[0.75]["wrong"]) == (1, 0)    # design→#4(0.71) 놓침
    assert rows[0.75]["missed_pairs"] == ["design→#4"]
    assert rows[0.70]["correct_texts"] == 3


def test_가장_적게_틀린_기준값_범위의_가운데를_고른다():
    rows = sweep(SCORES, TRUTH, [0.68, 0.69, 0.70, 0.71, 0.72])
    # 0.69 ~ 0.71 이 0개 틀림(0.68 은 coupon→#2 를 짝지음, 0.72 는 design→#4 를 놓침)
    assert best(rows) == {"min": 0.70, "errors": 0, "range": [0.69, 0.71]}


def test_결과_표는_기준값_줄마다_틀린_수와_예를_보인다():
    md = to_md(sweep(SCORES, TRUTH, [0.65, 0.70]), {"min": 0.70, "errors": 0, "range": [0.70, 0.70]})
    assert "| 0.65 | 0 | 1 | 2 / 3 | coupon→#2 |" in md
    assert "고른 기준값: **0.70**" in md


def test_검색_모드는_낱말이_모두_든_이슈를_늘_고른_것으로_본다():
    """검색 도구는 낱말 AND 결과에 임베딩 결과를 더한다. 낱말로 이미 찾은 #2 는 기준값과 상관없이 고른 것이다."""
    scores = {"coupon": {"#8": 0.80, "#2": 0.40}}
    rows = {r["min"]: r for r in sweep(scores, {"coupon": {"#8", "#2"}}, [0.70, 0.85], base={"coupon": {"#2"}})}
    assert (rows[0.70]["missed"], rows[0.70]["wrong"]) == (0, 0)
    assert rows[0.85]["missed_pairs"] == ["coupon→#8"]


def test_낱말이_모두_든_이슈():
    titles = {"#8": ("쿠폰 여러 장 같이 쓰기", "할인 순서"), "#2": ("쿠폰을 쓰면 배송비까지 할인됨", "")}
    assert word_and("쿠폰", titles) == {"#8", "#2"}
    assert word_and("쿠폰 할인", titles) == {"#8", "#2"}
    assert word_and("쿠폰 함께 사용", titles) == set()
