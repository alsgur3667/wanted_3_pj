"""라벨 대기열: 밤에 `ai:승인` 이슈를 모아 차례로 처리하고 아침 보고를 남긴다.

이 PC 에 로그인한 본인이 붙인 라벨만 실행한다(설계 7-6). 다른 사람의 승인으로 내 구독이 돌지 않게 하려는 것이다.
승인 뒤 본문이 바뀌면 실행하지 않고, 댓글은 작업에 넘기지 않는다.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from agent_host.jobs.cli_worker import LimitReached

PROPOSED, APPROVED, RUNNING, WAITING, BLOCKED = "ai:제안", "ai:승인", "ai:진행중", "ai:확인대기", "ai:막힘"
NIGHT_LIMIT = 10


def _when(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def select_approved(gh, repo: str, me: str) -> tuple[list[dict], list[dict]]:
    """(실행할 이슈, 건너뛴 이슈와 이유). 승인 시각과 본문 수정 시각은 GitHub 기록으로 비교한다.
    이 PC 가 승인 순간을 보지 못해도, 승인 뒤 밤이 되기 전에 바뀐 본문을 잡기 위해서다. 확인하지 못하면 실행하지 않는다."""
    picked, skipped = [], []
    for item in sorted(gh.approved_issues(repo), key=lambda i: i["number"]):
        number = item["number"]
        try:
            event = gh.label_event(repo, number, APPROVED)
            edited = gh.body_edited_at(repo, number)
        except Exception as e:  # noqa: BLE001
            skipped.append({"number": number, "reason": f"승인 기록을 확인하지 못했다: {str(e)[:200]}"})
            continue
        actor = (event or {}).get("actor")
        if actor is None:
            skipped.append({"number": number, "reason": "승인한 사람을 모른다"})
        elif actor != me:
            skipped.append({"number": number, "reason": f"다른 사람({actor})이 승인했다"})
        elif edited and _when(edited) > _when(event["at"]):
            skipped.append({"number": number, "reason": "승인 뒤 본문이 바뀌었다", "changed": True})
        else:
            picked.append(item)
    return picked, skipped


def _write_report(state_dir: Path, repo: str, report: dict) -> Path:
    lines = [f"# 밤샘 작업 보고 {datetime.now():%Y-%m-%d %H:%M}", "", f"저장소 `{repo}`", ""]
    for key, title in (("done", "완료"), ("gave_up", "포기"), ("blocked", "막힘"), ("failed", "실패"), ("skipped", "건너뜀")):
        lines += [f"## {title} {len(report[key])}건", ""]
        lines += [f"- #{r['number']} {r.get('title', '')} {r.get('reason', '')}".rstrip() for r in report[key]] or ["- 없음"]
        lines.append("")
    if report["limit_reset_at"]:
        lines += [f"사용 한도에 닿아 멈췄다. 풀리는 시각 {datetime.fromtimestamp(report['limit_reset_at']):%m/%d %H:%M}.", ""]
    if report["left"]:
        lines += ["남은 승인 이슈: " + ", ".join(f"#{n}" for n in report["left"]), ""]
    path = Path(state_dir) / "reports" / f"{datetime.now():%Y-%m-%d-%H%M%S}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def run_night(gh, repo: str, me: str, runner: Callable[[dict], str], state_dir: Path, limit: int = NIGHT_LIMIT) -> dict:
    """runner(이슈) 는 끝 상태(done · gave_up · needs_info)를 돌려준다. 사용 한도면 LimitReached 를 낸다."""
    state_dir = Path(state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)
    picked, skipped = select_approved(gh, repo, me)
    report = {"done": [], "gave_up": [], "blocked": [], "failed": [], "skipped": [], "left": [], "limit_reset_at": None}
    for item in skipped:
        if item.pop("changed", False):
            gh.set_labels(repo, item["number"], add=[BLOCKED], remove=[APPROVED])
            gh.comment(repo, item["number"], f"승인 뒤 본문이 바뀌었다. 내용을 확인하고 `{APPROVED}`를 다시 붙여 주세요.")
        report["skipped"].append(item)
    for index, item in enumerate(picked):
        if index >= limit:
            report["left"] = [i["number"] for i in picked[index:]]
            break
        number = item["number"]
        gh.set_labels(repo, number, add=[RUNNING], remove=[APPROVED])
        # 제목과 본문만 넘긴다. 승인 뒤 달린 댓글은 지시로 쓰지 않는다
        job = {"number": number, "title": item["title"], "text": f"{item['title']}\n\n{item.get('body') or ''}"}
        try:
            status = runner(job)
        except LimitReached as e:
            gh.set_labels(repo, number, add=[APPROVED], remove=[RUNNING])
            report["limit_reset_at"] = e.reset_at
            report["left"] = [i["number"] for i in picked[index:]]
            break
        except Exception as e:  # noqa: BLE001 — 한 작업이 터져도 다음 작업은 한다
            gh.set_labels(repo, number, add=[BLOCKED], remove=[RUNNING])
            gh.comment(repo, number, f"작업이 실패했다: {str(e)[:300]}")
            report["failed"].append({"number": number, "title": item["title"], "reason": str(e)[:300]})
            continue
        if status == "needs_info":
            gh.set_labels(repo, number, add=[BLOCKED], remove=[RUNNING])
            gh.comment(repo, number, "정보가 모자라 구현하지 않았다. 작업 보고서의 질문을 확인해 주세요.")
            report["blocked"].append({"number": number, "title": item["title"]})
        else:
            gh.set_labels(repo, number, add=[WAITING], remove=[RUNNING])
            report["gave_up" if status == "gave_up" else "done"].append({"number": number, "title": item["title"]})
    report["path"] = str(_write_report(state_dir, repo, report))
    return report


class GhCli:
    """공식 gh CLI 로 GitHub 를 부른다. 토큰은 gh 가 관리한다."""

    def _run(self, *args: str) -> str:
        done = subprocess.run(["gh", *args], capture_output=True, encoding="utf-8", errors="replace")
        if done.returncode != 0:
            raise RuntimeError(f"gh 실패: {done.stderr[:300]}")
        return done.stdout

    def me(self) -> str:
        return self._run("api", "user", "--jq", ".login").strip()

    def approved_issues(self, repo: str) -> list[dict]:
        rows = json.loads(self._run("issue", "list", "-R", repo, "--label", APPROVED, "--state", "open", "--limit", "100",
                                    "--json", "number,title,body,labels"))
        return [{**r, "labels": [x["name"] for x in r["labels"]]} for r in rows]

    def body_edited_at(self, repo: str, number: int) -> str | None:
        owner, name = repo.split("/", 1)
        query = ("query($o:String!,$n:String!,$i:Int!){repository(owner:$o,name:$n){issue(number:$i){lastEditedAt}}}")
        return json.loads(self._run("api", "graphql", "-f", f"query={query}", "-F", f"o={owner}", "-F", f"n={name}", "-F", f"i={number}"))[
            "data"]["repository"]["issue"]["lastEditedAt"]

    def label_event(self, repo: str, number: int, label: str) -> dict | None:
        """이 라벨을 마지막으로 붙인 사람과 시각. 이슈 이벤트에서 읽는다."""
        events = json.loads(self._run("api", "--paginate", "--slurp", f"repos/{repo}/issues/{number}/events"))
        flat = [e for page in events for e in page] if events and isinstance(events[0], list) else events
        labeled = [e for e in flat if e.get("event") == "labeled" and (e.get("label") or {}).get("name") == label]
        if not labeled:
            return None
        return {"actor": (labeled[-1].get("actor") or {}).get("login"), "at": labeled[-1].get("created_at")}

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
