"""파일 내용 색인 — SQLite FTS5(trigram).

trigram은 글자 세 개씩 잘라 색인하므로 한국어도 조사를 떼지 않고 부분 일치로 찾는다.
검색은 LIKE로 한다: 세 글자 이상이면 trigram 색인을 타고, «견적»처럼 두 글자도 찾을 수 있다.
파일별 수정 시각 · 크기를 기억해 바뀐 파일만 다시 읽는다. DB는 내 PC에만 있다.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from fileflow.extract import ExtractError, extract, kind_of
from fileflow.ocr import OCRReader, OCRUnavailable

SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
    path TEXT PRIMARY KEY, mtime REAL NOT NULL, size INTEGER NOT NULL, kind TEXT NOT NULL, indexed_at TEXT NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(path UNINDEXED, loc UNINDEXED, text, tokenize='trigram');
"""
# 예상 시간(초/파일). 이미지는 CPU OCR이라 오래 걸린다(장당 약 3.3초, 10/22 실측)
SECONDS = {"image": 3.5, "pdf": 0.3, "office": 0.05, "text": 0.01}
MAX_FILES = 500
MAX_BYTES = 50 * 1024 * 1024
SNIPPET = 40


@dataclass
class IndexPlan:
    folder: Path
    new: list[Path] = field(default_factory=list)
    changed: list[Path] = field(default_factory=list)
    same: list[Path] = field(default_factory=list)
    removed: list[Path] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)  # 폴더 안 색인 대상 전체, 종류별

    @property
    def todo(self) -> list[Path]:
        return self.new + self.changed

    @property
    def estimate_seconds(self) -> float:
        return sum(SECONDS[kind_of(p)] for p in self.todo)


@dataclass
class IndexReport:
    indexed: int = 0
    removed: int = 0
    remaining: int = 0
    skipped: list[tuple[Path, str]] = field(default_factory=list)


@dataclass(frozen=True)
class Hit:
    path: Path
    loc: str
    snippet: str


class ContentIndex:
    def __init__(self, db_path: Path, ocr: OCRReader | None = None, extractor: Callable = extract):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.ocr, self.extractor = ocr, extractor
        with self._db() as db:
            db.executescript(SCHEMA)

    def _db(self):
        return _Tx(sqlite3.connect(self.db_path))

    # --- 훑기 ---

    def scan(self, folder: Path) -> IndexPlan:
        folder = Path(folder)
        plan = IndexPlan(folder)
        with self._db() as db:
            known = {row[0]: (row[1], row[2]) for row in db.execute(
                "SELECT path, mtime, size FROM files WHERE path LIKE ? ESCAPE '\\'", (_like_prefix(folder),))}
        seen = set()
        for path in sorted(p for p in folder.rglob("*") if p.is_file() and kind_of(p)):
            kind = kind_of(path)
            plan.counts[kind] = plan.counts.get(kind, 0) + 1
            key = str(path)
            seen.add(key)
            st = path.stat()
            if key not in known:
                plan.new.append(path)
            elif known[key] != (st.st_mtime, st.st_size):
                plan.changed.append(path)
            else:
                plan.same.append(path)
        plan.removed = [Path(p) for p in known if p not in seen]
        return plan

    # --- 색인 ---

    def build(self, plan: IndexPlan, limit: int = MAX_FILES, max_bytes: int = MAX_BYTES) -> IndexReport:
        report = IndexReport()
        with self._db() as db:
            for path in plan.removed:
                self._forget(db, path)
                report.removed += 1
        todo = plan.todo
        report.remaining = max(0, len(todo) - limit)
        for path in todo[:limit]:
            try:
                st = path.stat()
                if st.st_size > max_bytes:
                    report.skipped.append((path, f"파일이 너무 크다({st.st_size // (1024 * 1024)}MB)"))
                    continue
                chunks = self.extractor(path, ocr=self.ocr)
            except (ExtractError, OCRUnavailable, OSError) as e:
                report.skipped.append((path, str(e)))
                continue
            with self._db() as db:
                self._forget(db, path)
                db.executemany("INSERT INTO chunks (path, loc, text) VALUES (?, ?, ?)",
                               [(str(path), c.loc, c.text) for c in chunks])
                db.execute("INSERT INTO files VALUES (?, ?, ?, ?, ?)",
                           (str(path), st.st_mtime, st.st_size, kind_of(path), datetime.now(timezone.utc).isoformat()))
            report.indexed += 1
        return report

    @staticmethod
    def _forget(db, path: Path) -> None:
        db.execute("DELETE FROM chunks WHERE path = ?", (str(path),))
        db.execute("DELETE FROM files WHERE path = ?", (str(path),))

    # --- 검색 ---

    def search(self, query: str, folders: list[Path], limit: int = 20) -> list[Hit]:
        terms = [t for t in query.split() if t]
        if not terms or not folders:
            return []
        where = " AND ".join("text LIKE ? ESCAPE '\\'" for _ in terms)
        scope = " OR ".join("path LIKE ? ESCAPE '\\'" for _ in folders)
        args = [f"%{_escape(t)}%" for t in terms] + [_like_prefix(Path(f)) for f in folders]
        with self._db() as db:
            rows = db.execute(f"SELECT path, loc, text FROM chunks WHERE ({where}) AND ({scope}) ORDER BY path, rowid",
                              args).fetchall()
        hits, seen = [], set()
        for path, loc, text in rows:
            if (path, loc) in seen:
                continue
            seen.add((path, loc))
            hits.append(Hit(Path(path), loc, _snippet(text, terms[0])))
            if len(hits) >= limit:
                break
        return hits

    def status(self, folders: list[Path]) -> dict:
        if not folders:
            return {"files": 0, "by_kind": {}}
        scope = " OR ".join("path LIKE ? ESCAPE '\\'" for _ in folders)
        with self._db() as db:
            kinds = [r[0] for r in db.execute(f"SELECT kind FROM files WHERE {scope}", [_like_prefix(Path(f)) for f in folders])]
        return {"files": len(kinds), "by_kind": dict(Counter(kinds))}


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _like_prefix(folder: Path) -> str:
    """폴더 안 경로만 고르는 LIKE 패턴. «자료»가 «자료2»를 잡지 않게 구분자까지 붙인다."""
    base = str(folder).rstrip("\\/")
    sep = "\\" if "\\" in base else "/"
    return _escape(base + sep) + "%"


def _snippet(text: str, term: str) -> str:
    flat = " ".join(text.split())
    at = flat.lower().find(term.lower())
    if at < 0:
        return flat[: SNIPPET * 2]
    start, end = max(0, at - SNIPPET), min(len(flat), at + len(term) + SNIPPET)
    return ("…" if start else "") + flat[start:end] + ("…" if end < len(flat) else "")


class _Tx:
    def __init__(self, db: sqlite3.Connection):
        self.db = db

    def __enter__(self) -> sqlite3.Connection:
        return self.db

    def __exit__(self, exc_type, *_):
        with closing(self.db):
            if exc_type is None:
                self.db.commit()
