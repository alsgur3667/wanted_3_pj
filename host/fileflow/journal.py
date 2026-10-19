"""옮긴 기록을 남긴다. 되돌리기의 근거다.

**사용자 파일은 건드리지 않는다.** 앱 자신의 기록 파일(JSONL) 하나만 쓴다.
파일을 옮기는 일은 여전히 `mover.py`만 한다.

왜 필요한가:
지금까지는 사람이 미리보기를 보고 승인했으니 잘못 옮길 일이 적었다. 앞으로 에이전트가
자동으로 분류하면 전제가 깨진다. **판단이 틀릴 수 있고, 사용자는 그 일이 있었는지도
모른다.** 되돌릴 수 없는 자동화는 만들면 안 된다.

왜 JSONL(한 줄에 JSON 하나)인가:
- 이어 쓰기만 하면 된다. 기존 내용을 다시 읽거나 고치지 않는다
- 중간이 깨져도 그 줄만 버리면 된다 (한 덩어리 JSON은 통째로 못 읽는다)
- 사람이 그냥 열어볼 수 있다
"""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

#: 기록 파일 위치를 바꾸는 환경 변수. 테스트에서 쓴다
JOURNAL_ENV = "FILEFLOW_JOURNAL"


def journal_path() -> Path:
    """기록 파일 위치.

    정리한 폴더 안에 두지 않는다. 사용자의 폴더를 더럽히고, 그 폴더를 다시 정리할 때
    자기 기록을 분류하게 된다. 윈도우가 앱 데이터를 두라고 정해 둔 곳에 둔다.
    """
    override = os.environ.get(JOURNAL_ENV)
    if override:
        return Path(override)
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return Path(base) / "FileFlow" / "journal.jsonl"


@dataclass(frozen=True)
class MovedFile:
    source: str
    destination: str
    size_bytes: int


@dataclass(frozen=True)
class Batch:
    """한 번의 정리에서 옮긴 것들."""

    batch_id: str
    at: datetime
    root: str
    moves: tuple[MovedFile, ...]

    @property
    def count(self) -> int:
        return len(self.moves)


def record(root: Path, moved) -> Batch | None:
    """옮긴 결과를 기록한다. 옮긴 게 없으면 기록하지 않는다(되돌릴 게 없다).

    `moved`는 `MoveReport.moved` — 실제로 옮겨진 것만이다. 건너뛰거나 실패한 것은
    디스크가 그대로라 되돌릴 대상이 아니다.
    """
    moves = tuple(
        MovedFile(str(o.source), str(o.destination), o.size_bytes)
        for o in moved
        if o.destination is not None
    )
    if not moves:
        return None

    batch = Batch(
        batch_id=uuid.uuid4().hex[:12],
        at=datetime.now(),
        root=str(root),
        moves=moves,
    )
    path = journal_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(
        {
            "batch_id": batch.batch_id,
            "at": batch.at.isoformat(timespec="seconds"),
            "root": batch.root,
            "moves": [
                {"source": m.source, "destination": m.destination, "size": m.size_bytes}
                for m in batch.moves
            ],
        },
        ensure_ascii=False,
    )
    with path.open("a", encoding="utf-8") as file:
        file.write(line + "\n")
    return batch


def read_batches() -> tuple[Batch, ...]:
    """기록을 오래된 것부터 읽는다. 깨진 줄은 건너뛴다."""
    path = journal_path()
    if not path.exists():
        return ()

    batches: list[Batch] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            data = json.loads(line)
            batches.append(
                Batch(
                    batch_id=data["batch_id"],
                    at=datetime.fromisoformat(data["at"]),
                    root=data["root"],
                    moves=tuple(
                        MovedFile(m["source"], m["destination"], m.get("size", 0))
                        for m in data["moves"]
                    ),
                )
            )
        except (json.JSONDecodeError, KeyError, ValueError):
            # 한 줄이 깨져도 나머지 기록은 살린다. 되돌리기를 통째로 잃는 것보다 낫다
            continue
    return tuple(batches)


def last_batch() -> Batch | None:
    batches = read_batches()
    return batches[-1] if batches else None


def find_batch(batch_id: str) -> Batch | None:
    for batch in read_batches():
        if batch.batch_id == batch_id:
            return batch
    return None
