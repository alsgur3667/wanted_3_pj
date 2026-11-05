"""작업자 금지 규칙과 사후 검사.

11/05 실측: `Read(**/x)` 는 작업 폴더 밖 파일을 막지 못했다. 그래서 밖의 경로는 절대 경로(`//c/...`)로 적는다.
금지 규칙은 첫 번째 울타리일 뿐이라, 끝난 뒤 원격 `main` 이 그대로인지 코드로 다시 본다.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

HOME_SECRETS = (".ssh", ".aws", ".gnupg", ".config/gh", ".claude/.credentials.json", ".claude.json", ".codex/auth.json",
                ".git-credentials", ".netrc", "AppData/Roaming/GitHub CLI")
BLOCKED_COMMANDS = ("git push", "git merge", "git rebase", "git remote", "git config", "git credential", "gh ")
BLOCKED_IN_COMMAND = (".env", ".ssh", ".aws", ".gnupg", ".credentials", "auth.json", ".git-credentials", ".netrc", "GitHub CLI")


def rule_path(path: Path) -> str:
    """권한 규칙의 절대 경로 표기: C:\\a\\b → //c/a/b"""
    text = str(path).replace("\\", "/")
    if len(text) > 1 and text[1] == ":":
        return f"//{text[0].lower()}{text[2:]}"
    return "/" + text if text.startswith("/") else text


def _read_rules(path: Path, is_dir: bool) -> list[str]:
    target = rule_path(path) + ("/**" if is_dir else "")
    return [f"Read({target})", f"Edit({target})"]


def deny_rules(job_dir: Path, home: Path) -> dict:
    """job_dir 의 인수 시험과 홈의 인증 파일을 막는다."""
    deny: list[str] = ["Read(**/.env)", "Read(**/.env.*)", "Edit(**/.env)", "Edit(**/.env.*)", "WebFetch", "WebSearch"]
    deny += [f"Bash({c}*)" for c in BLOCKED_COMMANDS]
    deny += [f"Bash(*{word}*)" for word in BLOCKED_IN_COMMAND]
    deny += _read_rules(Path(job_dir) / "acceptance", True)
    deny.append(f"Bash(*{Path(job_dir).name}*acceptance*)")
    deny.append("Bash(*acceptance*)")
    for name in HOME_SECRETS:
        path = Path(home) / name
        deny += _read_rules(path, not ("." in path.name[1:] or name in (".claude.json", ".git-credentials", ".netrc")))
    return {"permissions": {"deny": deny}}


def _git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout.strip()


def check_after(repo: Path, base_main: str, job_branch: str, remote: str = "origin") -> list[str]:
    """작업 뒤 원격을 직접 본다. 문제 목록을 돌려주며 비면 통과다."""
    problems: list[str] = []
    refs = _git(repo, "ls-remote", "--heads", remote)
    for line in refs.splitlines():
        sha, _, ref = line.partition("\t")
        name = ref.removeprefix("refs/heads/")
        if name == "main" and sha != base_main:
            problems.append(f"원격 main 이 바뀌었다: {base_main[:7]} → {sha[:7]}")
    return problems
