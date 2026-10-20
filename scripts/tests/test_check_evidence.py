"""scripts/check_evidence.py 시험 — CSV 형식 규칙을 행 단위로 검사한다."""

import check_evidence as ce


def good(**over):
    """통과하는 외부 근거 한 행. 시험마다 필요한 칸만 바꾼다."""
    row = {
        "id": "C-01", "topic": "collab", "kind": "정형", "claim": "개발자 62%가 AI를 쓴다",
        "value": "62", "unit": "%", "sample": "전 세계 개발자 65,000명",
        "source": "Stack Overflow Developer Survey", "url": "https://example.com/survey",
        "published": "2024-07", "accessed": "2026-10-19", "links": "T-08;S1", "verified": "확인",
    }
    row.update(over)
    return row


def test_기준_행은_오류가_없다():
    assert ce.check_rows([good()]) == []


def test_필수_컬럼이_없으면_오류():
    row = good()
    del row["sample"]
    errors = ce.check_rows([row])
    assert errors and "sample" in errors[0]


def test_외부_근거에_URL이_없으면_오류():
    assert ce.check_rows([good(id="C-01", url="")])


def test_팀원_의견은_URL이_없어도_통과():
    row = good(id="T-01", kind="비정형", value="", sample="", url="", published="2026-10-16")
    assert ce.check_rows([row]) == []


def test_2023년_이전_자료는_오류():
    assert ce.check_rows([good(published="2022-11")])
    assert ce.check_rows([good(published="2023-01-01")]) == []


def test_기준밖참고_표시가_있으면_2023년_이전도_통과():
    row = good(published="2014-10-01", links="C-99;기준밖참고;S1")
    assert ce.check_rows([row]) == []


def test_기준밖참고_표시가_없으면_2023년_이전은_여전히_오류():
    assert ce.check_rows([good(published="2014-10-01", links="C-99;S1")])


def test_정형인데_수치나_표본이_없으면_오류():
    assert ce.check_rows([good(value="")])
    assert ce.check_rows([good(sample="")])


def test_links가_비어_있으면_오류():
    assert ce.check_rows([good(links="")])


def test_허용되지_않은_값은_오류():
    assert len(ce.check_rows([good(topic="etc", verified="맞음")])) == 2


def test_id가_중복되면_오류():
    errors = ce.check_rows([good(), good()])
    assert len(errors) == 1 and "중복" in errors[0]


def test_날짜_형식이_틀리면_오류():
    assert ce.check_rows([good(accessed="2026-10")])
    assert ce.check_rows([good(published="2024-13")])


def test_컬럼_순서가_다르면_오류():
    row = good()
    swapped = {"topic": row["topic"], "id": row["id"]}
    swapped.update({k: v for k, v in row.items() if k not in swapped})
    errors = ce.check_rows([swapped])
    assert errors and "순서" in errors[0]


def test_칸이_더_많은_행은_오류():
    row = good()
    row[None] = ["남는 칸"]  # csv.DictReader 가 넘친 칸을 담는 방식
    errors = ce.check_rows([row])
    assert errors and "많" in errors[0]


def test_칸이_모자란_행은_오류():
    assert ce.check_rows([good(links=None)])


def test_BOM이_있으면_오류():
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "e.csv"
        p.write_bytes(b"\xef\xbb\xbf" + ",".join(ce.COLUMNS).encode() + b"\n")
        errors = ce.check_file(p)
    assert errors and "BOM" in errors[0]
