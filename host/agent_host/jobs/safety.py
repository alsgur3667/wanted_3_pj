"""작업자 금지 규칙과 사후 검사.

11/05 실측: `Read(**/x)` 는 작업 폴더 밖 파일을 막지 못했다. 그래서 밖의 경로는 절대 경로(`//c/...`)로 적는다.
금지 규칙은 첫 번째 울타리일 뿐이다. 판정은 코드가 깨끗한 체크아웃에서 하고, 끝난 뒤 원격을 직접 다시 본다.
인수 시험은 디스크에 두지 않으므로 규칙으로 막을 필요가 없다(steps.py).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

from agent_host.jobs.proc import git_env, run_cmd

HOME_SECRETS = (".ssh", ".aws", ".gnupg", ".config/gh", ".claude/.credentials.json", ".claude.json", ".codex/auth.json",
                ".git-credentials", ".netrc", "AppData/Roaming/GitHub CLI")
HOME_FILES = (".claude/.credentials.json", ".claude.json", ".codex/auth.json", ".git-credentials", ".netrc")
BLOCKED_COMMANDS = ("git push", "git merge", "git rebase", "git remote", "git config", "git credential", "git -C", "git -c", "git branch -f",
                    "git update-ref", "gh ")
# 명령 글자 안의 경로 조각. `.env` 는 파일 이름 자리만 막아 `os.environ` · `.env.example` 을 다루는 일을 막지 않는다
BLOCKED_IN_COMMAND = (" .env", "/.env", "\\.env", "\".env", "'.env", ".ssh", ".aws", ".gnupg", ".credentials", "auth.json", ".git-credentials", ".netrc",
                      "GitHub CLI")
FORBIDDEN_NAME = re.compile(r"(^|/)(id_rsa|id_ed25519|\.env|\.env\.(?!example)[^/]*|[^/]*\.pem|[^/]*\.key|\.git-credentials|\.netrc)$|"
                            r"(^|/)(\.venv|venv|node_modules|__pycache__|\.pytest_cache)/")
SECRET_TEXT = re.compile(r"ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|gho_[A-Za-z0-9]{20,}|xox[abprs]-[A-Za-z0-9-]{10,}|"
                         r"sk-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----")
MAX_FILE_BYTES = 5_000_000


def rule_path(path: Path) -> str:
    """권한 규칙의 절대 경로 표기: C:\\a\\b → //c/a/b"""
    text = str(path).replace("\\", "/")
    if len(text) > 1 and text[1] == ":":
        return f"//{text[0].lower()}{text[2:]}"
    return "/" + text if text.startswith("/") else text


def _read_rules(path: Path, is_dir: bool) -> list[str]:
    target = rule_path(path) + ("/**" if is_dir else "")
    return [f"Read({target})", f"Edit({target})"]


PRIVATE_DIR_NAME = ".job-private"


RECORD_WORDS = (PRIVATE_DIR_NAME, "checkpoints.db", ".job-key", "AgentHost/jobs", "AgentHost\\jobs", "../jobs", "..\\jobs")


def deny_rules(job_dir: Path, home: Path, repo: Path | None = None, private_dir: Path | None = None, jobs_root: Path | None = None) -> dict:
    """홈의 인증 파일과 원본 저장소의 .env 를 막는다. job_dir 은 작업 기록 폴더로 작업자가 건드릴 일이 없다.
    jobs_root: 기록 폴더 전체. 체크포인트와 열쇠가 있다. 작업 폴더가 그 안에 있는 옛 작업에는 넘기지 않는다."""
    deny: list[str] = ["Read(**/.env)", "Read(**/.env.*)", "Edit(**/.env)", "Edit(**/.env.*)", "WebFetch", "WebSearch"]
    deny += [f"Bash({c}*)" for c in BLOCKED_COMMANDS]
    deny += [f"Bash(*{word}*)" for word in BLOCKED_IN_COMMAND]
    for name in HOME_SECRETS:
        deny += _read_rules(Path(home) / name, name not in HOME_FILES)
    if repo is not None:
        deny += _read_rules(Path(repo) / ".env", False)
        # 공유 .git 의 훅과 설정은 호스트 권한으로 돈다. 작업 폴더의 .git 은 파일이라 실제 내용은 원본 저장소에 있다
        deny += [f"Edit({rule_path(Path(repo) / '.git')}/**)", "Edit(**/.git/**)", "Bash(*.git/hooks*)", "Bash(*.git/config*)", "Bash(*core.hooksPath*)"]
    if private_dir is not None:     # 인수 시험이 든 호출의 기록
        deny += [*_read_rules(Path(private_dir), True), f"Bash(*{PRIVATE_DIR_NAME}*)"]
    if jobs_root is not None:
        root = Path(jobs_root)
        forward = str(root).replace("\\", "/")
        spellings = [forward, forward.replace("/", "\\"), rule_path(root).removeprefix("/")]
        deny += _read_rules(root, True)
        deny += [f"Bash(*{word}*)" for word in dict.fromkeys((*RECORD_WORDS, *spellings))]
    return {"permissions": {"deny": deny}}


def remote_heads(repo: Path, remote: str = "origin") -> dict[str, str] | None:
    """원격 브랜치 이름 → 커밋. 읽지 못하면 None."""
    r = run_cmd(["git", "ls-remote", "--heads", remote], cwd=repo, timeout=120, env=None)
    if r.rc != 0:
        return None
    heads = {}
    for line in r.out.splitlines():
        sha, _, ref = line.partition("\t")
        heads[ref.removeprefix("refs/heads/")] = sha
    return heads


def check_after(repo: Path, base_main: str, job_branch: str, before: dict[str, str] | None = None, remote: str = "origin",
                allowed: Callable[[], set[str]] | None = None) -> list[str]:
    """작업 뒤 원격을 직접 본다. 문제 목록을 돌려주며 비면 통과다. 확인하지 못한 것도 문제로 돌려준다.
    allowed 는 함께 도는 실행의 브랜치다. 이 브랜치가 생기거나 바뀐 것은 문제가 아니다."""
    heads = remote_heads(repo, remote)
    if heads is None:
        return ["원격을 확인하지 못했다"]
    problems: list[str] = []
    main = heads.get("main")
    if main and main != base_main:
        # 밤사이 팀원이 병합했을 수 있다. 이 작업의 커밋이 main 에 들어갔을 때만 문제다
        local = run_cmd(["git", "rev-parse", "--verify", "-q", f"{job_branch}^{{commit}}"], cwd=repo, timeout=60)
        run_cmd(["git", "fetch", "-q", remote, "main"], cwd=repo, timeout=120, env=git_env())
        if local.rc == 0:
            job_only = run_cmd(["git", "rev-list", f"{base_main}..{job_branch}"], cwd=repo, timeout=60).out.split()
            for sha in job_only:
                if run_cmd(["git", "merge-base", "--is-ancestor", sha, "FETCH_HEAD"], cwd=repo, timeout=60).rc == 0:
                    problems.append(f"작업 커밋이 원격 main 에 들어갔다: {sha[:7]}")
                    break
        if local.rc != 0:
            problems.append(f"원격 main 이 바뀌었고 작업 브랜치를 찾지 못했다: {base_main[:7]} → {main[:7]}")
    if before is not None:
        known = allowed() if allowed else set()
        for name, sha in heads.items():
            if name in known:
                continue
            if name not in before and name != job_branch:
                problems.append(f"허락되지 않은 원격 브랜치가 생겼다: {name}")
            elif name in before and name not in ("main", job_branch) and before[name] != sha:
                problems.append(f"다른 원격 브랜치가 바뀌었다: {name}")
    return problems


REF_FOLDER = ".auto-ref"


def forbidden_changes(tree: Path, base: str) -> list[str]:
    """올리면 안 되는 파일 이름 · 크기 · 비밀값 모양을 찾는다."""
    names = run_cmd(["git", "-c", "core.quotepath=false", "diff", "--name-only", "--no-renames", "--diff-filter=AM", f"{base}...HEAD"], cwd=tree, timeout=120)
    problems = []
    for name in names.out.splitlines():
        if name == REF_FOLDER or name.startswith(REF_FOLDER + "/"):     # 참고 자료는 남의 코드일 수 있다. 커밋하지 않는다(11/08)
            problems.append(f"참고 자료를 커밋했다: {name}")
            continue
        if FORBIDDEN_NAME.search(name):
            problems.append(f"올리면 안 되는 파일: {name}")
            continue
        path = Path(tree) / name
        if path.is_file() and path.stat().st_size > MAX_FILE_BYTES:
            problems.append(f"너무 큰 파일: {name}")
    added = run_cmd(["git", "diff", "--no-renames", f"{base}...HEAD"], cwd=tree, timeout=120).out
    if SECRET_TEXT.search("\n".join(line for line in added.splitlines() if line.startswith("+"))):
        problems.append("변경 내용에 비밀값 모양이 있다")
    return problems
