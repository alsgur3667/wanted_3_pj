"""동시 실행에서 공유 자원이 버티는지 잰다. 저장소는 고치지 않는다.
실행: cd host && python ../docs/tests/scripts/concurrency_probe.py <결과.json>
쓰는 코드: 실제 SqliteSaver · checkpoint_serde · load_sealer · RunRecords.event · prepare 와 같은 git 명령 순서."""
import json
import multiprocessing as mp
import shutil
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import TypedDict

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from agent_host.jobs.__main__ import CHECKPOINT_WAIT_SEC
from agent_host.jobs.records import RunRecords, default_masker
from agent_host.jobs.sealing import checkpoint_serde, load_sealer


class S(TypedDict):
    n: int
    blob: str


def make_graph(home: Path, nodes: int, size: int):
    conn = sqlite3.connect(home / "checkpoints.db", check_same_thread=False, timeout=CHECKPOINT_WAIT_SEC)   # open_graph 과 같은 연결
    g = StateGraph(S)
    for i in range(nodes):
        g.add_node(f"n{i}", lambda s: {"n": s["n"] + 1, "blob": "x" * size})
        g.add_edge(START if i == 0 else f"n{i-1}", f"n{i}")
    g.add_edge(f"n{nodes-1}", END)
    return g.compile(checkpointer=SqliteSaver(conn, serde=checkpoint_serde(load_sealer(home)))), conn


def one_job(home: Path, job: str, nodes: int, size: int) -> dict:
    out = {"job": job, "error": None, "n": None, "sec": None}
    t0 = time.perf_counter()
    conn = None
    try:
        graph, conn = make_graph(home, nodes, size)
        cfg = {"configurable": {"thread_id": job}}
        graph.invoke({"n": 0, "blob": ""}, cfg)
        out["n"] = graph.get_state(cfg).values["n"]
    except Exception as e:  # noqa: BLE001
        out["error"] = f"{type(e).__name__}: {str(e)[:200]}"
    finally:
        if conn:
            conn.close()
    out["sec"] = time.perf_counter() - t0
    return out


def proc_job(args):
    return one_job(*args)


def check_db(home: Path) -> dict:
    c = sqlite3.connect(home / "checkpoints.db")
    row = {"integrity": c.execute("pragma integrity_check").fetchone()[0], "journal": c.execute("pragma journal_mode").fetchone()[0],
           "checkpoints": c.execute("select count(*) from checkpoints").fetchone()[0], "threads": c.execute("select count(distinct thread_id) from checkpoints").fetchone()[0]}
    c.close()
    return row


def checkpoint_case(kind: str, workers: int, jobs: int, nodes: int, size: int) -> dict:
    home = Path(tempfile.mkdtemp(prefix="cp_"))
    args = [(home, f"job-{i}", nodes, size) for i in range(jobs)]
    t0 = time.perf_counter()
    if kind == "thread":
        with ThreadPoolExecutor(workers) as ex:
            rows = list(ex.map(lambda a: one_job(*a), args))
    else:
        with mp.get_context("spawn").Pool(workers) as pool:
            rows = pool.map(proc_job, args)
    wall = time.perf_counter() - t0
    bad = [r for r in rows if r["error"]]
    wrong = [r for r in rows if not r["error"] and r["n"] != nodes]
    res = {"case": f"체크포인트 {kind} {workers}개", "jobs": jobs, "nodes": nodes, "size": size, "errors": len(bad), "wrong_state": len(wrong),
           "error_samples": sorted({r["error"] for r in bad})[:3], "wall": round(wall, 2), "job_p50": round(statistics.median(r["sec"] for r in rows), 2),
           **check_db(home)}
    shutil.rmtree(home, ignore_errors=True)
    return res


def blocked_writer_case(hold: float) -> dict:
    """다른 쪽이 쓰기 잠금을 오래 쥐면 어떻게 되나. sqlite3 기본 대기는 5초다."""
    home = Path(tempfile.mkdtemp(prefix="lock_"))
    one_job(home, "seed", 2, 10)
    holder = sqlite3.connect(home / "checkpoints.db", check_same_thread=False, isolation_level=None)
    holder.execute("BEGIN IMMEDIATE")
    result = {}
    th = threading.Thread(target=lambda: result.update(one_job(home, "victim", 2, 10)))
    th.start()
    time.sleep(hold)
    holder.execute("COMMIT")
    holder.close()
    th.join()
    out = {"case": f"쓰기 잠금 {hold}초 유지", "error": result["error"], "sec": round(result["sec"], 2), "n": result["n"]}
    shutil.rmtree(home, ignore_errors=True)
    return out


def key_case(kind: str, workers: int) -> dict:
    """빈 기록 폴더에서 동시에 열쇠를 만들 때."""
    errs, rounds = [], 15
    for _ in range(rounds):
        home = Path(tempfile.mkdtemp(prefix="key_"))
        with ThreadPoolExecutor(workers) as ex:
            futs = [ex.submit(load_sealer, home) for _ in range(workers)]
            for f in futs:
                e = f.exception()
                if e:
                    errs.append(f"{type(e).__name__}: {str(e)[:120]}")
        shutil.rmtree(home, ignore_errors=True)
    return {"case": f"열쇠 동시 생성 {kind} {workers}개", "rounds": rounds, "errors": len(errs), "samples": sorted(set(errs))[:3]}


def events_case(workers: int, per: int, size: int) -> dict:
    """실행 기록 한 벌을 여러 스레드가 함께 쓸 때 줄이 찢어지나."""
    home = Path(tempfile.mkdtemp(prefix="ev_"))
    run = RunRecords(home, "r1", default_masker())
    with ThreadPoolExecutor(workers) as ex:
        list(ex.map(lambda w: [run.event("job_start", w, "y" * size) for _ in range(per)], range(workers)))
    path = run.dir / "events.jsonl"
    bad = total = 0
    for line in path.read_text(encoding="utf-8").splitlines():
        total += 1
        try:
            json.loads(line)
        except ValueError:
            bad += 1
    out = {"case": f"events.jsonl 스레드 {workers}개 줄 {size}자", "expected": workers * per, "lines": total, "broken": bad, "failures": run.failures}
    shutil.rmtree(home, ignore_errors=True)
    return out


def git(*a, cwd):
    return subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)


def git_case(workers: int, rounds: int) -> dict:
    """prepare 의 순서 그대로: fetch → rev-parse → worktree prune → worktree add -B. 이어서 커밋 · push."""
    root = Path(tempfile.mkdtemp(prefix="gt_"))
    origin, repo = root / "o.git", root / "repo"
    git("init", "-q", "--bare", "-b", "main", str(origin), cwd=root)
    git("clone", "-q", str(origin), str(repo), cwd=root)
    for c in (["config", "user.email", "t@example.invalid"], ["config", "user.name", "t"], ["checkout", "-q", "-b", "main"]):
        git(*c, cwd=repo)
    (repo / "a.txt").write_text("a", encoding="utf-8")
    git("add", ".", cwd=repo)
    git("commit", "-qm", "init", cwd=repo)
    git("push", "-q", "origin", "main", cwd=repo)
    fails: dict[str, list[str]] = {"fetch": [], "add": [], "commit": [], "push": []}

    def job(name: str):
        tree = root / "w" / name
        f = git("fetch", "-q", "origin", "main", cwd=repo)
        if f.returncode:
            fails["fetch"].append(f.stderr[:160])
        base = git("rev-parse", "origin/main", cwd=repo).stdout.strip()
        git("worktree", "prune", cwd=repo)
        a = git("worktree", "add", "-q", "-B", name, str(tree), base, cwd=repo)
        if a.returncode:
            fails["add"].append(a.stderr[:160])
            return name, False
        (tree / f"{name}.txt").write_text(name, encoding="utf-8")
        git("add", ".", cwd=tree)
        c = git("commit", "-qm", name, cwd=tree)
        if c.returncode:
            fails["commit"].append((c.stderr or c.stdout)[:160])
            return name, False
        p = git("push", "-q", "origin", f"{name}:{name}", cwd=tree)
        if p.returncode:
            fails["push"].append(p.stderr[:160])
            return name, False
        return name, True

    names, ok = [], 0
    t0 = time.perf_counter()
    for r in range(rounds):
        batch = [f"job-{r}-{i}" for i in range(workers)]
        names += batch
        with ThreadPoolExecutor(workers) as ex:
            ok += sum(1 for _, good in ex.map(job, batch) if good)
    wall = time.perf_counter() - t0
    # 살아 있는 작업 폴더가 prune 에 지워지지 않았나
    alive = 0
    for n in names:
        if git("status", "--short", cwd=root / "w" / n).returncode == 0 if (root / "w" / n).exists() else False:
            alive += 1
    remote = len(git("for-each-ref", "refs/heads", cwd=origin).stdout.splitlines()) - 1
    res = {"case": f"git 준비·push {workers}개 × {rounds}회", "total": len(names), "ok": ok, "alive_worktrees": alive, "remote_branches": remote, "wall": round(wall, 1),
           "fails": {k: {"n": len(v), "samples": sorted(set(v))[:2]} for k, v in fails.items()}}
    shutil.rmtree(root, ignore_errors=True)
    return res


def main():
    out = []
    def add(r):
        out.append(r)
        print(json.dumps(r, ensure_ascii=False), flush=True)
    for workers in (1, 3, 6):
        add(checkpoint_case("thread", workers, workers * 4, 12, 2000))
    for workers in (3, 6):
        add(checkpoint_case("process", workers, workers * 4, 12, 2000))
    add(checkpoint_case("thread", 6, 24, 12, 200_000))     # 큰 상태(설계 · 지적 원문이 쌓인 경우)
    add(blocked_writer_case(3))
    add(blocked_writer_case(8))
    add(key_case("thread", 6))
    add(events_case(6, 200, 200))
    add(events_case(6, 100, 20000))
    add(git_case(3, 5))
    add(git_case(6, 5))
    Path(sys.argv[1]).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
