"""근거 CSV(evidence.csv) 형식 검사.

사용: python scripts/check_evidence.py [경로 ...]
경로를 생략하면 docs/research/data/evidence.csv 를 검사한다.
오류가 없으면 한 줄 OK 를 찍고 0, 있으면 `파일:행` 형식으로 모두 찍고 1 로 끝난다.
"""

import csv
import re
import sys
from datetime import date
from pathlib import Path

COLUMNS = [
    "id", "topic", "kind", "claim", "value", "unit", "sample",
    "source", "url", "published", "accessed", "links", "verified",
]
TOPICS = {"collab", "ai", "both"}
KINDS = {"정형", "비정형"}
VERIFIED = {"확인", "미확인", "불일치"}
ID_PATTERN = re.compile(r"^(T|C|A)-[0-9]{2,}$")
DATE_PATTERN = re.compile(r"^([0-9]{4})(?:-([0-9]{2}))?(?:-([0-9]{2}))?$")
MIN_YEAR = 2023
OUTSIDE_MARK = "기준밖참고"  # links 에 이 토큰이 있으면 2023년 이전 발행도 허용
DEFAULT_PATH = Path("docs/research/data/evidence.csv")


def _valid_date(year: int, month: int | None, day: int | None) -> bool:
    """실제로 있는 날짜인지 확인한다(월 · 일은 생략 가능)."""
    try:
        date(year, month or 1, day or 1)
    except ValueError:
        return False
    return True


def _check_published(text: str, out_of_range_ok: bool = False) -> str | None:
    """published 검사. 문제가 있으면 오류 문구, 없으면 None.

    out_of_range_ok 가 True 이면(links 에 기준밖참고 표시) 연도 하한 검사만 건너뛴다.
    """
    m = DATE_PATTERN.match(text)
    if not m or (m.group(3) and not m.group(2)):
        return f"published '{text}'는 YYYY, YYYY-MM, YYYY-MM-DD 중 하나여야 한다"
    year, month, day = int(m.group(1)), m.group(2), m.group(3)
    if not _valid_date(year, int(month) if month else None, int(day) if day else None):
        return f"published '{text}'는 없는 날짜다"
    if year < MIN_YEAR and not out_of_range_ok:
        return f"published '{text}'는 {MIN_YEAR}년 이전 자료라 쓸 수 없다"
    return None


def _check_accessed(text: str) -> str | None:
    """accessed 검사(YYYY-MM-DD 만 허용)."""
    m = re.fullmatch(r"([0-9]{4})-([0-9]{2})-([0-9]{2})", text)
    if not m:
        return f"accessed '{text}'는 YYYY-MM-DD 형식이어야 한다"
    if not _valid_date(int(m.group(1)), int(m.group(2)), int(m.group(3))):
        return f"accessed '{text}'는 없는 날짜다"
    return None


def _check_header(fields: list[str]) -> list[str]:
    """머리글이 COLUMNS 와 이름 · 순서까지 같은지 검사한다."""
    missing = [c for c in COLUMNS if c not in fields]
    extra = [c for c in fields if c not in COLUMNS]
    errors = []
    if missing:
        errors.append(f"1행: 필수 컬럼이 없다: {', '.join(missing)}")
    if extra:
        errors.append(f"1행: 정해지지 않은 컬럼이 있다: {', '.join(extra)}")
    if not errors and fields != COLUMNS:
        errors.append(f"1행: 컬럼 순서가 다르다. 기대: {','.join(COLUMNS)}")
    return errors


def check_rows(rows: list[dict[str, str]]) -> list[str]:
    """행 목록을 검사해 오류 메시지 목록을 돌려준다. 비어 있으면 통과.

    행 번호는 CSV 파일 기준이다(머리글이 1행, 첫 데이터가 2행).
    """
    errors: list[str] = []

    # 머리글 검사: 첫 행의 키로 빠진 컬럼을 찾는다
    if rows:
        # dict 는 삽입 순서를 지키므로 키 순서가 곧 머리글 순서다. None 키는 넘친 칸이다
        header_errors = _check_header([k for k in rows[0] if k is not None])
        if header_errors:
            return header_errors

    seen: dict[str, int] = {}
    for n, row in enumerate(rows, start=2):
        # 값이 None(칸 부족)이어도 빈 문자열로 본다
        get = lambda k: (row.get(k) or "").strip()  # noqa: E731
        rid = get("id")
        tag = f"{n}행({rid or 'id 없음'})"

        def err(msg: str) -> None:
            errors.append(f"{tag}: {msg}")

        # DictReader 는 넘친 칸을 None 키에, 모자란 칸을 None 값에 담는다
        if None in row:
            err("칸이 머리글보다 많다")
        if any(row.get(c) is None for c in COLUMNS):
            err("칸이 머리글보다 적다")

        if not ID_PATTERN.match(rid):
            err(f"id '{rid}'는 T-01, C-01, A-01 같은 형식이어야 한다")
        elif rid in seen:
            err(f"id '{rid}'가 {seen[rid]}행과 중복된다")
        else:
            seen[rid] = n

        if get("topic") not in TOPICS:
            err(f"topic '{get('topic')}'는 허용되지 않는다(collab, ai, both)")
        if get("kind") not in KINDS:
            err(f"kind '{get('kind')}'는 허용되지 않는다(정형, 비정형)")
        if get("verified") not in VERIFIED:
            err(f"verified '{get('verified')}'는 허용되지 않는다(확인, 미확인, 불일치)")

        if not get("claim"):
            err("claim이 비어 있다")
        if not get("source"):
            err("source가 비어 있다")

        # 팀원 의견(T-)만 URL 없이 허용
        if not rid.startswith("T-") and not get("url"):
            err("외부 근거인데 url이 비어 있다")

        # 정형 수치는 값과 표본이 있어야 일반화 오류를 막을 수 있다
        if get("kind") == "정형":
            if not get("value"):
                err("정형 근거인데 value가 비어 있다")
            if not get("sample"):
                err("정형 근거인데 sample(조사 대상 · 표본)이 비어 있다")

        if not get("links"):
            err("links가 비어 있다(팀원 의견 또는 PRD 시나리오와 이어야 한다)")

        outside = OUTSIDE_MARK in [t.strip() for t in get("links").split(";")]
        msg = _check_published(get("published"), outside)
        if msg:
            err(msg)
        msg = _check_accessed(get("accessed"))
        if msg:
            err(msg)

    return errors


def check_file(path: Path) -> list[str]:
    """파일 하나를 읽어 검사하고 `파일:행` 머리를 붙인 오류를 돌려준다."""
    try:
        with open(path, "rb") as f:
            if f.read(3) == b"\xef\xbb\xbf":
                return [f"{path}:1행: BOM이 붙어 있다. BOM 없는 UTF-8로 저장해야 한다"]
        with open(path, encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            rows = list(reader)
            header = reader.fieldnames
    except (OSError, UnicodeDecodeError) as e:
        return [f"{path}: 파일을 읽을 수 없다({e})"]
    if not rows:
        # 머리글만 있는 파일도 컬럼은 검사한다
        errs = _check_header(list(header or []))
    else:
        errs = check_rows(rows)
    return [f"{path}:{e}" for e in errs]


def main(argv: list[str]) -> int:
    paths = [Path(a) for a in argv] or [DEFAULT_PATH]
    errors = [e for p in paths for e in check_file(p)]
    if errors:
        print("\n".join(errors))
        print(f"오류 {len(errors)}건")
        return 1
    print(f"OK: {', '.join(str(p) for p in paths)} 형식 검사를 통과했다")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
