"""되돌리기 테스트 — 기록(journal)과 복원(mover.undo_batch).

자동 분류를 붙이기 전에 만든 안전장치다. 판단이 틀렸을 때 빠져나올 길이 없으면
자동화를 만들면 안 된다.

기록 파일은 conftest가 테스트마다 임시 경로로 바꿔 둔다 (진짜 사용자 기록을 건드리지 않게).
"""

from __future__ import annotations

import json

import pytest

from fileflow.journal import (
    find_batch,
    journal_path,
    last_batch,
    read_batches,
    record,
)
from fileflow.mover import (
    UNDO_FAILED,
    UNDO_RESTORED,
    UNDO_SKIPPED,
    apply_plan,
    undo_batch,
)
from fileflow.planner import build_plan
from fileflow.safety import validate_root
from fileflow.scanner import scan


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "a.jpg").write_bytes(b"x" * 10)
    (tmp_path / "b.pdf").write_bytes(b"y" * 20)
    (tmp_path / "c.mp3").write_bytes(b"z" * 30)
    return tmp_path


def organize(folder, excluded=()):
    plan = build_plan(scan(validate_root(folder)))
    report = apply_plan(plan, excluded)
    return report, record(folder, report.moved)


def names(folder):
    return sorted(p.name for p in folder.iterdir() if p.is_file())


# --- 기록 -----------------------------------------------------------------


def test_옮긴_것을_기록한다(folder):
    report, batch = organize(folder)
    assert batch is not None
    assert batch.count == 3
    assert {m.source.rsplit("\\", 1)[-1] for m in batch.moves} == {"a.jpg", "b.pdf", "c.mp3"}
    assert journal_path().exists()


def test_옮긴_게_없으면_기록하지_않는다(tmp_path):
    """되돌릴 게 없는데 기록만 쌓이면 '마지막 정리'가 엉뚱한 걸 가리킨다."""
    _, batch = organize(tmp_path)
    assert batch is None
    assert read_batches() == ()


def test_건너뛴_파일은_기록하지_않는다(folder):
    from fileflow.safety import taken_key

    _, batch = organize(folder, excluded={taken_key(folder / "b.pdf")})
    assert batch.count == 2
    assert all("b.pdf" not in m.source for m in batch.moves)


def test_기록이_쌓인다(folder, tmp_path):
    other = tmp_path.parent / "다른폴더"
    other.mkdir()
    (other / "z.png").write_bytes(b"x")

    organize(folder)
    organize(other)
    batches = read_batches()
    assert len(batches) == 2
    assert last_batch().batch_id == batches[-1].batch_id
    assert find_batch(batches[0].batch_id) is not None
    assert find_batch("없는아이디") is None


def test_한_줄이_깨져도_나머지를_살린다(folder):
    """되돌리기를 통째로 잃는 것보다 한 줄을 버리는 쪽이 낫다."""
    organize(folder)
    with journal_path().open("a", encoding="utf-8") as file:
        file.write("{깨진 줄\n")
        file.write(json.dumps({"batch_id": "x", "at": "엉터리날짜", "root": "r", "moves": []}) + "\n")

    assert len(read_batches()) == 1


def test_기록이_없으면_마지막도_없다():
    assert last_batch() is None
    assert read_batches() == ()


# --- 되돌리기 --------------------------------------------------------------


def test_옮긴_파일을_원래_자리로_되돌린다(folder):
    _, batch = organize(folder)
    assert names(folder) == []  # 전부 하위 폴더로 갔다

    report = undo_batch(batch)
    assert len(report.restored) == 3
    assert report.skipped == () and report.failed == ()
    assert names(folder) == ["a.jpg", "b.pdf", "c.mp3"]
    assert (folder / "a.jpg").read_bytes() == b"x" * 10  # 내용 그대로


def test_되돌려도_빈_폴더는_남는다(folder):
    """이 프로그램은 삭제를 하지 않는다. 빈 폴더 하나가 삭제 기능보다 낫다."""
    _, batch = organize(folder)
    undo_batch(batch)
    assert (folder / "Images").is_dir()
    assert list((folder / "Images").iterdir()) == []


def test_원래_자리에_같은_이름이_있으면_덮어쓰지_않는다(folder):
    _, batch = organize(folder)
    (folder / "a.jpg").write_text("새 파일", encoding="utf-8")  # 같은 이름의 새 파일이 생겼다

    report = undo_batch(batch)
    assert len(report.restored) == 2
    assert [o.result for o in report.outcomes].count(UNDO_SKIPPED) == 1
    assert (folder / "a.jpg").read_text(encoding="utf-8") == "새 파일"        # 새 파일 그대로
    assert (folder / "Images" / "a.jpg").read_bytes() == b"x" * 10  # 옮긴 것도 그대로


def test_옮긴_파일이_사라졌으면_건너뛴다(folder):
    _, batch = organize(folder)
    (folder / "Images" / "a.jpg").unlink()  # 사용자가 지웠다

    report = undo_batch(batch)
    assert len(report.restored) == 2
    skipped = report.skipped
    assert len(skipped) == 1
    assert "그 자리에 없다" in skipped[0].reason


def test_되돌리다_실패해도_나머지는_되돌린다(folder, monkeypatch):
    _, batch = organize(folder)
    real_rename = type(folder).rename

    def selective(self, target):
        if self.name == "b.pdf":
            raise PermissionError("사용 중")
        return real_rename(self, target)

    monkeypatch.setattr(type(folder), "rename", selective)
    report = undo_batch(batch)

    assert len(report.restored) == 2
    assert [o.result for o in report.failed] == [UNDO_FAILED]
    assert "사용 중이거나" in report.failed[0].reason


def test_되돌리기를_두_번_해도_안전하다(folder):
    _, batch = organize(folder)
    undo_batch(batch)
    report = undo_batch(batch)  # 같은 기록으로 또

    assert report.restored == ()
    assert len(report.skipped) == 3  # 이미 원래 자리에 있다
    assert names(folder) == ["a.jpg", "b.pdf", "c.mp3"]


def test_되돌린_결과가_모두_분류된다(folder):
    _, batch = organize(folder)
    report = undo_batch(batch)
    assert len(report.outcomes) == batch.count
    assert {o.result for o in report.outcomes} <= {UNDO_RESTORED, UNDO_SKIPPED, UNDO_FAILED}


def test_기록은_옮긴_것만_담는다(folder):
    """`record()`에 결과 전체를 넘겨도 되돌릴 수 있는 것만 들어가야 한다."""
    from fileflow.safety import taken_key

    plan = build_plan(scan(validate_root(folder)))
    report = apply_plan(plan, {taken_key(folder / "b.pdf")})
    batch = record(folder, report.outcomes)  # moved가 아니라 전체를 넘긴다

    assert batch.count == 2
    assert all("None" not in m.destination for m in batch.moves)


def test_되돌리는_순서가_결과를_바꾸지_않는다(folder):
    """원본은 맨 위, 목적지는 그 아래 폴더라 서로 겹치지 않는다."""
    _, batch = organize(folder)
    sources = {m.source for m in batch.moves}
    destinations = {m.destination for m in batch.moves}
    assert sources.isdisjoint(destinations)
