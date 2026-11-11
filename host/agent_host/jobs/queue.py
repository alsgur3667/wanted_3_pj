"""라벨 대기열: 밤에 `ai:승인` 이슈를 모아 차례로 처리하고 아침 보고를 남긴다.

이 PC 에 로그인한 본인이 붙인 라벨만 실행한다(설계 7-6). 다른 사람의 승인으로 내 구독이 돌지 않게 하려는 것이다.
승인 뒤 제목 · 본문이 바뀌면 실행하지 않고, 댓글은 작업에 넘기지 않는다. 각 작업 직전에 다시 확인해 밤 중 취소도 받는다.
사람이 없으므로 GitHub 호출이 실패해도 밤을 끝내지 않고, 보고서는 작업마다 다시 쓴다. 죽었다 켜면 이 PC 가 맡았던 진행중 이슈를 이어 간다.
"""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from datetime import datetime
from pathlib import Path

from agent_host.jobs.cli_worker import LimitReached
from agent_host.jobs.direction import body_hash
from agent_host.jobs.integration import IntegrationDiverged, RetryLater
from agent_host.jobs.proc import run_cmd
from agent_host.jobs.records import replace_file

PROPOSED, APPROVED, RUNNING, WAITING, BLOCKED = "ai:제안", "ai:승인", "ai:진행중", "ai:확인대기", "ai:막힘"
DIRECTION = "ai:방향"     # 방향에서 나온 이슈. 실행기는 이 라벨이 아니라 방향 기록으로 이슈를 고른다(11/08 설계 «권한 경계»)
ALL_LABELS = (PROPOSED, APPROVED, RUNNING, WAITING, BLOCKED, DIRECTION)
NIGHT_LIMIT = 10
READ_RETRY_WAITS = (5, 30, 120)
NOT_REPEATABLE = (("issue", "comment"), ("issue", "create"), ("pr", "comment"), ("pr", "create"))     # 반영된 뒤 응답만 끊겼으면 다시 보낼 때 둘이 된다
_AFTER = re.compile(r"(\d+)=(\d+(?:,\d+)*)")
FAILS_TO_STOP = 2    # 로그인 만료처럼 모든 작업이 실패할 때 대기열 전체를 막힘으로 만들지 않는다
GH_TIMEOUT = 120
NET_ERRORS = re.compile(r"wsarecv|wsasend|connection (was )?(reset|refused|aborted)|connection.*aborted|timeout|timed out|TLS handshake|\bEOF\b|no such host|HTTP 50[234]", re.IGNORECASE)


def _when(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def check_approval(gh, repo: str, number: int, me: str) -> tuple[str | None, str | None, bool]:
    """(승인 시각, 건너뛸 이유, 내용이 바뀌었나). 승인 시각과 수정 시각은 GitHub 기록으로 비교한다.
    이 PC 가 승인 순간을 보지 못해도 바뀐 내용을 잡기 위해서다. 확인하지 못하면 실행하지 않는다."""
    try:
        event = gh.label_event(repo, number, APPROVED)
        edited = gh.content_edited_at(repo, number)
    except Exception as e:  # noqa: BLE001
        return None, f"승인 기록을 확인하지 못했다: {str(e)[:200]}", False
    actor = (event or {}).get("actor")
    if actor is None:
        return None, "승인한 사람을 모른다", False
    if actor != me:
        return None, f"다른 사람({actor})이 승인했다", False
    if edited and _when(edited) > _when(event["at"]):
        return None, "승인 뒤 내용이 바뀌었다", True
    return event["at"], None, False


def select_approved(gh, repo: str, me: str) -> tuple[list[dict], list[dict]]:
    """(실행할 이슈, 건너뛴 이슈와 이유)."""
    picked, skipped = [], []
    for item in sorted(gh.approved_issues(repo), key=lambda i: i["number"]):
        at, reason, changed = check_approval(gh, repo, item["number"], me)
        if reason:
            skipped.append({"number": item["number"], "reason": reason, **({"changed": True} if changed else {})})
        else:
            picked.append({**item, "approved_at": at})
    return picked, skipped


def _write_report(path: Path, repo: str, report: dict) -> None:
    # 30분마다 도는 회차가 빈 보고를 쌓으면 내용 있는 보고를 찾기 어렵다(11/05 밤 14개)
    if not path.exists() and not any(report[k] for k in ("done", "gave_up", "blocked", "failed", "skipped", "left", "warnings", "limit_reset_at", "stopped")):
        return
    lines = [f"# 자동화 작업 보고 {datetime.now():%Y-%m-%d %H:%M}", "", f"저장소 `{repo}`", ""]
    for key, title in (("done", "완료"), ("gave_up", "포기"), ("blocked", "막힘"), ("failed", "실패"), ("skipped", "건너뜀")):
        lines += [f"## {title} {len(report[key])}건", ""]
        lines += [" ".join(str(x) for x in (f"- #{r['number']}", r.get("title", ""), r.get("reason", ""), r.get("url", "")) if x) for r in report[key]] or ["- 없음"]
        lines.append("")
    if report["limit_reset_at"]:
        lines += [f"사용 한도에 닿아 멈췄다. 풀리는 시각 {datetime.fromtimestamp(report['limit_reset_at']):%m/%d %H:%M}.", ""]
    if report["stopped"]:
        lines += [f"연달아 실패해 밤을 멈췄다: {report['stopped']}", ""]
    if report["left"]:
        lines += ["남은 승인 이슈: " + ", ".join(f"#{n}" for n in report["left"]), ""]
    if report["warnings"]:
        lines += ["## GitHub 호출 실패", "", *[f"- {w}" for w in report["warnings"]], ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def parse_after(values: list[str]) -> dict[int, set[int]]:
    """`36=35,34` 를 {36: {35, 34}} 로. 형식이 틀리면 ValueError."""
    order: dict[int, set[int]] = {}
    for value in values:
        found = _AFTER.fullmatch(value.strip())
        if not found:
            raise ValueError(f"--after 형식이 틀렸다: {value} (예: 36=35,34)")
        number, needs = int(found.group(1)), {int(x) for x in found.group(2).split(",")}
        if number in needs:
            raise ValueError(f"이슈가 자기 자신을 기다린다: {value}")
        order.setdefault(number, set()).update(needs)
    return order


def check_order(after: dict[int, set[int]], numbers: set[int], merged: set[int]) -> str | None:
    """순환이 있으면 이유를 돌려준다. 맡지 않은 앞 이슈는 그 이슈만 건너뛰고 나머지는 돈다."""
    used = {n: v for n, v in after.items() if n in numbers}
    state: dict[int, int] = {}

    def walk(n: int) -> bool:
        if state.get(n) == 1:
            return True
        if state.get(n) == 2:
            return False
        state[n] = 1
        cycle = any(walk(x) for x in used.get(n, ()) if x in used)
        state[n] = 2
        return cycle
    if any(walk(n) for n in sorted(used)):
        return "--after 에 순환이 있다"
    return None


def _normalize(result) -> dict:
    return {"status": result, "detail": "", "url": ""} if isinstance(result, str) else {"detail": "", "url": "", **result}


def run_night(gh, repo: str, me: str, runner: Callable[[dict], object], state_dir: Path, limit: int = NIGHT_LIMIT,
              until: float | None = None, clock: Callable[[], float] = time.time, sleep: Callable[[float], None] = time.sleep,
              on_event: Callable[..., None] | None = None, parallel: int = 1, after: dict[int, set[int]] | None = None,
              merged: set[int] | None = None, on_plan: Callable[[list[dict]], None] | None = None,
              chosen: list[dict] | None = None, should_stop: Callable[[], bool] | None = None, chosen_label: str = DIRECTION) -> dict:
    """runner(이슈) 는 끝 상태(문자열이나 status · detail · url 사전)를 돌려준다. 사용 한도면 LimitReached 를 낸다.
    until(유닉스 초) 전에 한도가 풀리면 기다렸다 이어 가고, 아니면 멈춘다.
    parallel 개까지 함께 돌린다. runner 만 작업 스레드에서 돌고, GitHub · 보고 · running.json 은 이 스레드만 고친다.
    after 는 {이슈: 앞 이슈들}, merged 는 지난 실행에서 이미 합친 이슈다.
    chosen 은 방향 기록에서 고른 이슈({number, title, body_hash, approved_at})다. 주면 승인 라벨 대신 본문 해시로 바뀌었는지 본다(11/08).
    should_stop 이 참이면 새 이슈를 시작하지 않는다(사람의 멈춤 요청).
    chosen_label 은 고른 이슈를 시작할 때 떼는 라벨이다. 방향은 ai:방향, 앱에서 맡긴 묶음은 ai:승인(11/11)."""
    state_dir = Path(state_dir)
    (state_dir / "reports").mkdir(parents=True, exist_ok=True)
    report_path = state_dir / "reports" / f"{datetime.now():%Y-%m-%d-%H%M%S}.md"
    report: dict = {"done": [], "gave_up": [], "blocked": [], "failed": [], "skipped": [], "left": [], "limit_reset_at": None, "stopped": "",
                    "warnings": [], "path": str(report_path)}

    def notify(kind: str, issue: int | None = None, note: str = "") -> None:
        """기록이 고장 나도 밤은 계속된다."""
        if on_event:
            try:
                on_event(kind, issue, note)
            except Exception:  # noqa: BLE001
                pass

    def safely(call: Callable, what: str):
        """라벨 · 댓글 실패로 밤을 끝내지 않는다. 보고에 남긴다."""
        try:
            return call()
        except Exception as e:  # noqa: BLE001
            report["warnings"].append(f"{what}: {str(e)[:200]}")
            return None

    def read_issue(number: int) -> dict | None:
        """11/06: 연결이 잠깐 끊긴 것을 승인 취소로 잘못 알고 건너뛰었다. 몇 번 더 읽는다."""
        for wait in (*READ_RETRY_WAITS, None):
            now = safely(lambda: gh.issue(repo, number), f"#{number} 읽기")
            if now is not None or wait is None:
                return now
            sleep(wait)
        return None

    def block_changed(number: int) -> None:
        safely(lambda: gh.set_labels(repo, number, add=[BLOCKED], remove=[APPROVED]), f"#{number} 라벨")
        safely(lambda: gh.comment(repo, number, f"승인 뒤 내용이 바뀌었다. 확인하고 `{APPROVED}`를 다시 붙여 주세요."), f"#{number} 댓글")

    safely(lambda: gh.ensure_labels(repo, ALL_LABELS), "라벨 준비")
    running_path = state_dir / f"running-{repo.replace('/', '--')}.json"     # 저장소별이다. 전역이면 다른 저장소의 같은 번호 이슈로 이어 간다
    running: dict = json.loads(running_path.read_text(encoding="utf-8")) if running_path.exists() else {}

    def save_running() -> None:
        temp = running_path.with_name(f"{running_path.name}.tmp")
        temp.write_text(json.dumps(running, ensure_ascii=False), encoding="utf-8")
        replace_file(temp, running_path)

    # 죽기 전에 이 PC 가 맡았던 이슈. 다른 PC 의 진행중 이슈는 기록이 없으므로 건드리지 않는다
    recovered = []
    mine = {int(c["number"]) for c in chosen} if chosen is not None else None
    for number, job in sorted(running.items(), key=lambda kv: int(kv[0])):
        if mine is not None and int(number) not in mine:     # 방향 덩어리는 자기 이슈만 잇는다. 남의 기록은 그대로 둔다
            continue
        now = safely(lambda n=int(number): gh.issue(repo, n), f"#{number} 읽기")
        if now and RUNNING in now.get("labels", []):
            recovered.append(job)
        elif now:
            running.pop(number)
    save_running()

    picked, skipped = (list(chosen), []) if chosen is not None else select_approved(gh, repo, me)
    for item in skipped:
        if item.pop("changed", False):
            block_changed(item["number"])
        report["skipped"].append(item)
    _write_report(report_path, repo, report)

    if chosen is not None:     # 끊긴 덩어리를 이을 때 맡았던 이슈는 복구 경로로만 돈다
        picked = [p for p in picked if str(p["number"]) not in running]
    queue: list[dict] = [{**job, "resuming": True} for job in recovered] + picked
    merged = set(merged or ())
    after = {n: set(v) for n, v in (after or {}).items()}
    problem = check_order(after, {i["number"] for i in queue}, merged)
    if problem:
        report["stopped"] = problem
        report["left"] += [i["number"] for i in queue]
        _write_report(report_path, repo, report)
        return report

    if on_plan:
        safely(lambda: on_plan([{"number": i["number"], "title": i["title"], "after": sorted(after.get(i["number"], ()))} for i in queue]), "계획 기록")

    def begin(item: dict) -> dict | None:
        """시작해도 되는지 다시 확인하고 작업을 맡는다. 시작할 때의 목록을 믿지 않는다. 밤 중에 라벨을 떼거나 내용을 고쳤을 수 있다."""
        number = item["number"]
        if item.get("resuming"):
            return {k: item[k] for k in ("number", "title", "text", "approved_at")}
        now = read_issue(number)
        if now is None:     # 끊긴 것과 취소된 것은 다르다. 승인을 그대로 두어 다음 실행이 처리한다
            report["left"].append(number)
            return None
        if chosen is not None:     # 방향의 이슈: 만들 때의 본문과 같아야 한다
            if chosen_label == APPROVED and APPROVED not in now.get("labels", []):
                # 앱에서 맡긴 이슈인데 승인 라벨이 없다. 기다리는 사이 터미널 auto 같은 다른 실행이 맡았거나 사람이 뗐다(최종 검토 6)
                report["skipped"].append({"number": number, "title": item["title"], "reason": "다른 실행이 이미 맡았다(ai:승인 라벨이 없다)"})
                _write_report(report_path, repo, report)
                return None
            if body_hash(now.get("body") or "") != item["body_hash"]:
                report["skipped"].append({"number": number, "title": item["title"], "reason": "본문이 바뀌었다"})
                _write_report(report_path, repo, report)
                return None
            job = {"number": number, "title": now["title"], "text": f"{now['title']}\n\n{now.get('body') or ''}", "approved_at": item["approved_at"]}
            running[str(number)] = job
            save_running()
            safely(lambda: gh.set_labels(repo, number, add=[RUNNING], remove=[chosen_label]), f"#{number} 라벨")
            return job
        if APPROVED not in now.get("labels", []):
            report["skipped"].append({"number": number, "title": item["title"], "reason": "밤 중에 승인이 취소됐다"})
            return None
        at, reason, changed = check_approval(gh, repo, number, me)
        if reason:
            if changed:
                block_changed(number)
            report["skipped"].append({"number": number, "title": item["title"], "reason": reason})
            _write_report(report_path, repo, report)
            return None
        # 제목과 본문만 넘긴다. 승인 뒤 달린 댓글은 지시로 쓰지 않는다
        job = {"number": number, "title": now["title"], "text": f"{now['title']}\n\n{now.get('body') or ''}", "approved_at": at}
        running[str(number)] = job
        save_running()
        safely(lambda: gh.set_labels(repo, number, add=[RUNNING], remove=[APPROVED]), f"#{number} 라벨")
        return job

    fails = 0

    def settle(job: dict, result: dict) -> bool:
        """끝난 작업을 기록한다. 연속 실패로 새 작업을 멈춰야 하면 참이다."""
        nonlocal fails
        number = job["number"]
        running.pop(str(number), None)
        save_running()
        status, detail, url = result["status"], result["detail"], result["url"]
        notify("job_end", number, status)
        row = {"number": number, "title": job["title"], **({"reason": detail} if detail else {}), **({"url": url} if url else {})}
        if status in ("done", "gave_up"):
            word = "완료" if status == "done" else "포기"
            safely(lambda: gh.set_labels(repo, number, add=[WAITING], remove=[RUNNING]), f"#{number} 라벨")
            safely(lambda: gh.comment(repo, number, "\n".join(x for x in (f"자동화 작업 {word}.", url, detail) if x)), f"#{number} 댓글")
            report[status].append(row)
            fails = 0
        elif status == "needs_info":
            safely(lambda: gh.set_labels(repo, number, add=[BLOCKED], remove=[RUNNING]), f"#{number} 라벨")
            safely(lambda: gh.comment(repo, number, f"정보가 모자라 구현하지 않았다.\n\n{detail}\n\n답을 적은 뒤 `{APPROVED}`를 다시 붙여 주세요."), f"#{number} 댓글")
            report["blocked"].append(row)
            fails = 0
        else:
            safely(lambda: gh.set_labels(repo, number, add=[BLOCKED], remove=[RUNNING]), f"#{number} 라벨")
            safely(lambda: gh.comment(repo, number, f"작업이 실패했다({status}): {detail}"), f"#{number} 댓글")
            report["failed"].append({**row, "reason": detail or status})
            fails += 1
        _write_report(report_path, repo, report)
        if fails >= FAILS_TO_STOP:
            report["stopped"] = report["stopped"] or detail or status
            return True
        return False

    pending = list(queue)
    active: dict[Future, dict] = {}
    limited: list[tuple[dict, float | None]] = []     # 한도에 닿아 멈춘 작업과 풀리는 시각
    finished: set[int] = set(merged)    # 끝까지 완료해 뒤 이슈가 기댈 수 있는 이슈
    numbers = {i["number"] for i in queue}
    dead: set[int] = {x for needs in after.values() for x in needs} - numbers - merged     # 완료하지 못한 이슈. 맡지 않은 앞 이슈도 기다려도 끝나지 않는다
    taken = 0
    closing = False                     # 새 작업을 시작하지 않는다

    def start_ready(pool: ThreadPoolExecutor) -> None:
        nonlocal taken
        progress = True
        while progress:
            progress = False
            for item in list(pending):
                if len(active) >= parallel:
                    return
                if should_stop and should_stop():
                    return
                if taken >= limit:
                    return
                number = item["number"]
                needs = after.get(number, set())
                broken = sorted(needs & dead)
                if broken and not item.get("resuming"):
                    pending.remove(item)
                    dead.add(number)
                    reason = f"앞 이슈 #{broken[0]} 이 완료되지 않았다"     # 승인을 그대로 두어 다음 실행이 다시 집는다
                    report["skipped"].append({"number": number, "title": item["title"], "reason": reason})
                    notify("job_skipped", number, reason)
                    _write_report(report_path, repo, report)
                    progress = True     # 이 이슈에 기대는 이슈도 건너뛴다
                    break
                if needs - finished and not item.get("resuming"):
                    continue
                pending.remove(item)
                taken += 1
                job = begin(item)
                if job is None:
                    dead.add(number)
                    progress = True
                    break
                notify("job_start", number)
                active[pool.submit(runner, job)] = job
                progress = True
                break

    with ThreadPoolExecutor(max_workers=max(parallel, 1), thread_name_prefix="auto-job") as pool:
        while True:
            if not closing and not limited:
                start_ready(pool)
            if not active:
                if limited:
                    resets = [reset for _, reset in limited]
                    reset = None if any(r is None for r in resets) else max(resets)
                    if reset and until and reset < until:
                        for job, _ in limited:
                            notify("limit_wait", job["number"], str(reset))
                        sleep(max(reset - clock(), 0) + 60)
                        if should_stop and should_stop():     # 기다리는 동안 사람이 멈췄다. 맡은 기록을 두고 끝낸다
                            report["left"] += [job["number"] for job, _ in limited]
                            limited = []
                            break
                        waiting, limited = limited, []
                        for job, _ in waiting:      # 멈춘 작업부터 잇는다
                            notify("job_start", job["number"])
                            active[pool.submit(runner, job)] = job
                        continue
                    for job, _ in limited:
                        notify("limit_stop", job["number"], str(reset))
                    report["limit_reset_at"] = reset
                    # 라벨과 맡은 기록을 그대로 둔다. 다음 실행이 복구 경로로 이어 간다.
                    # 승인을 다시 붙이면 라벨 시각이 바뀌어 작업 번호가 달라지고 처음부터 다시 돈다
                    report["left"] += [job["number"] for job, _ in limited]
                break
            done, _ = wait(active, return_when=FIRST_COMPLETED)
            for future in done:
                job = active.pop(future)
                number = job["number"]
                try:
                    result = _normalize(future.result())
                except LimitReached as e:
                    limited.append((job, e.reset_at))
                    continue
                except IntegrationDiverged as e:    # 사람이 통합 브랜치를 고쳤을 수 있다. 더 합치지 않고 맡은 기록을 둔다
                    notify("job_paused", number, str(e)[:300])
                    report["stopped"] = str(e)
                    report["left"].append(number)
                    closing = True
                    dead.add(number)
                    continue
                except RetryLater as e:     # 원격이 잠깐 끊겼다. 인수 시험까지 끝낸 작업을 잃지 않게 다음 실행이 잇는다
                    notify("job_paused", number, str(e)[:300])
                    report["warnings"].append(f"#{number}: {str(e)[:200]}")
                    report["left"].append(number)
                    dead.add(number)
                    continue
                except Exception as e:  # noqa: BLE001 — 한 작업이 터져도 다음 작업은 한다
                    notify("crash", number, str(e)[:300])
                    result = {"status": "error", "detail": str(e)[:300], "url": ""}
                (finished if result["status"] == "done" else dead).add(number)
                if settle(job, result):
                    closing = True
    report["left"] += [i["number"] for i in pending]
    _write_report(report_path, repo, report)
    return report


class GhCli:
    """공식 gh CLI 로 GitHub 를 부른다. 토큰은 gh 가 관리한다."""

    def _run(self, *args: str) -> str:
        # 11/06: 연결이 몇 초 끊긴 것 때문에 승인 확인이 실패해 실행 전체가 이슈를 건너뛰었다
        for wait in (*READ_RETRY_WAITS, None):
            done = run_cmd(["gh", *args], timeout=GH_TIMEOUT)
            if done.rc == 0:
                return done.out
            if wait is None or args[:2] in NOT_REPEATABLE or not (done.timed_out or NET_ERRORS.search(done.err or "")):
                raise RuntimeError(f"gh 실패: {(done.err or ('시간 초과' if done.timed_out else ''))[:300]}")
            time.sleep(wait)
        raise AssertionError("도달하지 않는다")

    def me(self) -> str:
        return self._run("api", "user", "--jq", ".login").strip()

    def ensure_labels(self, repo: str, names) -> None:
        for name in names:
            self._run("label", "create", name, "-R", repo, "--force")

    def approved_issues(self, repo: str) -> list[dict]:
        rows = json.loads(self._run("issue", "list", "-R", repo, "--label", APPROVED, "--state", "open", "--limit", "100",
                                    "--json", "number,title,body,labels"))
        return [{**r, "labels": [x["name"] for x in r["labels"]]} for r in rows]

    def issue(self, repo: str, number: int) -> dict:
        r = json.loads(self._run("issue", "view", str(number), "-R", repo, "--json", "number,title,body,labels,author"))
        return {**r, "labels": [x["name"] for x in r["labels"]], "author": (r.get("author") or {}).get("login")}

    def issue_preview(self, repo: str, number: int) -> dict:
        """앱의 «이슈 맡기기» 미리보기: 본문과 라벨 · 작성자 · 갱신 시각 · 주소 · 댓글 수(11/11)."""
        r = json.loads(self._run("issue", "view", str(number), "-R", repo, "--json", "number,title,body,labels,author,updatedAt,url,comments"))
        return {**r, "labels": [x["name"] for x in r["labels"]], "author": (r.get("author") or {}).get("login"), "comments": len(r.get("comments") or [])}

    def open_issues(self, repo: str) -> list[dict]:
        return json.loads(self._run("issue", "list", "-R", repo, "--state", "open", "--limit", "200", "--json", "number,title"))

    def list_issues(self, repo: str) -> list[dict]:
        """앱의 «이슈 맡기기» 목록: 열린 이슈 100개까지, 라벨 이름과 갱신 시각을 함께(11/11)."""
        rows = json.loads(self._run("issue", "list", "-R", repo, "--state", "open", "--limit", "100", "--json", "number,title,labels,updatedAt"))
        return [{**r, "labels": [x["name"] for x in r["labels"]]} for r in rows]

    def close_issue(self, repo: str, number: int) -> None:
        self._run("issue", "close", str(number), "-R", repo)

    def _events(self, repo: str, number: int) -> list[dict]:
        pages = json.loads(self._run("api", "--paginate", "--slurp", f"repos/{repo}/issues/{number}/events"))
        return [e for page in pages for e in page] if pages and isinstance(pages[0], list) else pages

    def content_edited_at(self, repo: str, number: int) -> str | None:
        """본문 수정(lastEditedAt)과 제목 변경(renamed 이벤트) 중 늦은 시각."""
        owner, name = repo.split("/", 1)
        query = "query($o:String!,$n:String!,$i:Int!){repository(owner:$o,name:$n){issue(number:$i){lastEditedAt}}}"
        edited = json.loads(self._run("api", "graphql", "-f", f"query={query}", "-F", f"o={owner}", "-F", f"n={name}", "-F", f"i={number}"))[
            "data"]["repository"]["issue"]["lastEditedAt"]
        times = [t for t in (edited, *(e.get("created_at") for e in self._events(repo, number) if e.get("event") == "renamed")) if t]
        return max(times, key=_when) if times else None

    def label_event(self, repo: str, number: int, label: str) -> dict | None:
        """이 라벨을 마지막으로 붙인 사람과 시각. 이슈 이벤트에서 읽는다."""
        labeled = [e for e in self._events(repo, number) if e.get("event") == "labeled" and (e.get("label") or {}).get("name") == label]
        if not labeled:
            return None
        last = max(labeled, key=lambda e: _when(e["created_at"]))
        return {"actor": (last.get("actor") or {}).get("login"), "at": last.get("created_at")}

    def set_labels(self, repo: str, number: int, add=(), remove=()) -> None:
        args = ["issue", "edit", str(number), "-R", repo]
        for x in add:
            args += ["--add-label", x]
        for x in remove:
            args += ["--remove-label", x]
        self._run(*args)

    def comment(self, repo: str, number: int, text: str) -> None:
        self._run("issue", "comment", str(number), "-R", repo, "--body", text)

    def create_issue(self, repo: str, title: str, body: str, labels: list[str]) -> int:
        args = ["issue", "create", "-R", repo, "--title", title, "--body", body]
        for x in labels:
            args += ["--label", x]
        return int(self._run(*args).strip().rsplit("/", 1)[-1])
