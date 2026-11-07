"""여러 작업이 공유 기록을 동시에 쓸 때. 11/07 측정에서 열쇠 생성 오류와 실행 사건 유실을 찾았다."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agent_host.jobs.__main__ import open_graph
from agent_host.jobs.graph import job_status
from agent_host.jobs.records import RunRecords, default_masker
from agent_host.jobs.sealing import load_sealer
from agent_host.jobs.steps import Models


def test_열쇠를_동시에_만들어도_모두_같은_열쇠를_받는다(tmp_path):
    for round_no in range(15):
        home = tmp_path / str(round_no)
        barrier = threading.Barrier(6)

        def load(_):
            barrier.wait()
            sealer = load_sealer(home)
            return sealer.decrypt(*sealer.encrypt(b"same"))

        with ThreadPoolExecutor(6) as pool:
            assert list(pool.map(load, range(6))) == [b"same"] * 6
        one = load_sealer(home)
        assert one.decrypt(*load_sealer(home).encrypt(b"x")) == b"x"
        assert [p.name for p in home.iterdir()] == [".job-key"]     # 임시 파일을 남기지 않는다


def test_실행_사건을_동시에_써도_줄을_잃지_않는다(tmp_path):
    run = RunRecords(tmp_path, "r1", default_masker())
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda w: [run.event("job_start", w, "가" * 200) for _ in range(200)], range(6)))
    lines = (run.dir / "events.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1200
    assert all(json.loads(x)["kind"] == "job_start" for x in lines)
    assert run.failures == 0


def test_쓰기_잠금을_8초_쥐어도_체크포인트가_기다린다(tmp_path):
    home = tmp_path / "jobs"
    graph, _ = open_graph("a", tmp_path, Models("m", "m", "m", "m"), None, home=home, worker=object())
    job_status(graph, "a")     # 표를 만든다
    holder = sqlite3.connect(home / "checkpoints.db", isolation_level=None, check_same_thread=False)
    holder.execute("BEGIN IMMEDIATE")
    release = threading.Timer(8, lambda: holder.execute("COMMIT"))
    release.start()
    start = time.monotonic()
    saver = graph.checkpointer
    with saver.cursor() as cur:     # 실제 저장과 같은 쓰기 연결이다
        cur.execute("INSERT OR REPLACE INTO writes (thread_id, checkpoint_ns, checkpoint_id, task_id, idx, channel, type, value) VALUES ('t','','c','k',0,'x','y',x'00')")
    release.join()
    holder.close()
    assert time.monotonic() - start >= 7
