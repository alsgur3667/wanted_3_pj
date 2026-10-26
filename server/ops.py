"""서버 운영 도구 — 로컬 PC에서 ssh 로 GPU 서버를 확인 · 조작 · 배포한다.

서버에는 git 이 없다. 이 저장소의 server/ 폴더가 원본이고, push 로 묶어 보낸다.
우리 서비스는 compose 프로젝트 `oct3`, 컨테이너 이름 `oct3-<서비스>` 로만 다룬다.
공용 서버라 다른 사람 컨테이너는 읽기(status --all)만 하고 절대 바꾸지 않는다.

    python server/ops.py status [--all]          우리 컨테이너 · GPU · 마지막 배포 (--all: 서버 전체, 읽기만)
    python server/ops.py up <서비스> [--force]   서비스 하나 켜기(먼저 GPU 여유 확인)
    python server/ops.py down [<서비스>]         서비스 하나(없으면 우리 것 전부) 끄기
    python server/ops.py restart <서비스>        다시 띄우기
    python server/ops.py logs <서비스> [-n 200]  최근 로그
    python server/ops.py push [--allow-unmerged] 로컬 server/ 를 서버로 보내기(.env · models/ 보존)
    python server/ops.py pull <서버 경로> [-o 폴더]  팀 폴더 안의 파일을 로컬로 가져오기
    python server/ops.py tunnel <서비스>         서버 포트를 내 PC localhost 에 연결(Ctrl+C 로 끊기)
    python server/ops.py fetch <owner/name> [--revision R]  모델을 팀 폴더 models/ 에 내려받기(디스크 확인 먼저)
    python server/ops.py models                  받아 둔 모델과 크기
    python server/ops.py watchdog install|remove|status  감시 cron 줄 넣기 · 빼기 · 보기(우리 줄만)
    python server/ops.py monitor install|remove|status   GPU · RAM 기록 cron 줄 넣기 · 빼기 · 보기(우리 줄만)
    python server/ops.py monitor report [--days 7] [--no-open]  기록을 받아 HTML 보고서를 만들고 연다

모든 명령에 --dry-run 을 붙이면 실행하지 않고 보낼 명령만 출력한다.
접속 이름은 환경변수 OCT3_SSH_HOST(기본 wanted-server, ~/.ssh/config 의 Host)로 바꾼다.
"""

from __future__ import annotations

import argparse
import html as html_lib
import io
import json
import os
import posixpath
import re
import shlex
import subprocess
import sys
import tarfile
import urllib.request
import webbrowser
from datetime import datetime, timedelta
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent
REPO_DIR = SERVER_DIR.parent

REMOTE_ROOT = "~/WantedPotenUp/team/Oct-Proj-minhyuk-junho"   # 팀 폴더(서버)
PROJECT = "oct3"                                              # compose 프로젝트 이름 = 컨테이너 접두사
# 서비스 → 예약 포트. 호스트는 8210(게이트웨이)에 붙고, 게이트웨이가 호출을 기록하며 llm(8211)으로 넘긴다. 대시보드는 8240, 서버 호스트(팀 채팅)는 8766
SERVICES = {"gateway": 8210, "llm": 8211, "vision": 8215, "embed": 8220, "stt": 8230, "dashboard": 8240, "host": 8766}
VLLM_IMAGE = "vllm/vllm-openai@sha256:c1c9f6fd5c109ba7f0546a59f5b2f15fb87f64c77782e90a27b648b42a8e67c3"  # compose 기본값과 같게(#11)
WATCHDOG_MARK = "# oct3-watchdog"                                     # crontab 에서 우리 줄을 찾는 표식
MONITOR_MARK = "# oct3-monitor"                                       # 기록(monitor.sh) cron 줄 표식
MONITOR_MIN_FREE_MIB = 14000     # 경고 기준 기본값(작은 구성 추정 필요량). monitor.sh 기본값과 같게 둔다
_ALERTS_SEP = "@@oct3-alerts@@"  # 기록과 경고를 한 번에 받을 때 나누는 줄
_REPO_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._-]*$")
_REVISION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,99}$")

# 배포 묶음에서 빼는 것: 비밀값 · 캐시 · 시험
_EXCLUDE_DIRS = {"__pycache__", "tests", ".pytest_cache", ".venv", "venv", "node_modules"}   # 가상환경 · 패키지는 보내지 않는다(10/26 280MB)
_EXCLUDE_FILES = {".env"}


class OpsError(Exception):
    """사용자에게 그대로 보여 줄 수 있는 오류(잘못된 서비스 이름, 막힌 경로 등)."""


# ---------- 원격 명령 조립(순수 함수 — 시험 대상) ----------

def _check_service(svc: str) -> str:
    """우리 서비스 이름인지 확인한다. 아니면 OpsError — 남의 컨테이너를 건드리지 않게 하는 첫 관문."""
    if svc not in SERVICES:
        raise OpsError(f"알 수 없는 서비스: {svc!r}. 쓸 수 있는 것: {', '.join(SERVICES)}")
    return svc


# 켤 때 GPU 에서 잡을 양: vLLM 서비스는 «비율 × 전체», stt 는 고정 MiB. 기본값은 compose.yml 과 같게 둔다
GPU_NEED = {"llm": ("LLM_GPU_UTIL", "0.35"), "vision": ("VISION_GPU_UTIL", "0.35"),
            "embed": ("EMBED_GPU_UTIL", "0.10"), "stt": ("STT_NEED_MIB", "4000")}


def gpu_guard_script(svc: str) -> str:
    """켜기 전에 GPU 여유를 확인하는 스크립트(server/ 폴더에서 실행). 모자라면 숫자를 보여 주고 exit 3.

    동작: 서버 .env 에서 OCT3_GPU 와 그 서비스의 필요량 값을 읽는다(.env 를 실행하지 않고 글자로만 읽음).
          vLLM 은 켜는 순간 «비율 × 전체 메모리»를 잡으므로, 지금 남은 메모리가 그보다 작으면 켜지 않는다."""
    var, default = GPU_NEED[_check_service(svc)]
    if var == "STT_NEED_MIB":                       # stt 는 vLLM 이 아니라 필요량을 MiB 로 직접 적는다
        need = f"NEED=${var}"
    else:                                           # vLLM: 비율 × 전체 메모리
        need = f"NEED=$(awk -v u=\"${var}\" -v t=\"$TOTAL\" 'BEGIN{{printf \"%d\", u*t}}')"
    query = 'nvidia-smi -i "$OCT3_GPU" --query-gpu={} --format=csv,noheader,nounits | tr -d " "'
    return "; ".join([
        _env_value("OCT3_GPU", "1"),
        _env_value(var, default),
        f"FREE=$({query.format('memory.free')})",
        f"TOTAL=$({query.format('memory.total')})",
        need,
        f'if [ "$FREE" -lt "$NEED" ]; then echo "GPU $OCT3_GPU 여유 ${{FREE}}MiB < {svc} 필요 ${{NEED}}MiB — 켜지 않음(--force 로 무시)"; exit 3; fi',
        f'echo "GPU $OCT3_GPU 여유 ${{FREE}}MiB ≥ {svc} 필요 ${{NEED}}MiB"',
    ])


def _env_value(name: str, default: str) -> str:
    """서버 .env 에서 name 값을 글자로만 읽어 같은 이름의 셸 변수에 넣는다(.env 를 실행하지 않음). 없으면 기본값."""
    return f'{name}=$(sed -n "s/^{name}=//p" .env 2>/dev/null | tail -1); [ -n "${name}" ] || {name}={default}'


def compose_cmd(action: str, svc: str | None, force: bool = False) -> str:
    """compose 명령 한 줄을 만든다.

    입력: action(up · down · restart), svc(서비스 이름. down 만 None 허용 = 우리 프로젝트 전체),
          force(up 일 때 GPU 여유 확인을 건너뛸지)
    출력: 서버에서 실행할 셸 명령 문자열
    동작: 항상 `-p oct3` 로 우리 프로젝트에만 작용한다. 서비스는 profiles 로 기본 꺼져 있어서
          켤 때는 그 서비스의 profile 을 함께 넘긴다. up 은 먼저 GPU 여유를 확인한다(#10)."""
    base = f"cd {REMOTE_ROOT}/server && docker compose -p {PROJECT}"
    if action == "down" and svc is None:
        return f"{base} --profile '*' down"
    _check_service(svc or "")
    if action == "up":
        needs_gpu = svc in GPU_NEED                     # 게이트웨이처럼 GPU를 안 쓰는 서비스는 확인하지 않는다
        guard = "" if force or not needs_gpu else f"( {gpu_guard_script(svc)} ) && "
        return f"cd {REMOTE_ROOT}/server && {guard}docker compose -p {PROJECT} --profile {svc} up -d {svc}"
    if action == "down":
        return f"{base} --profile {svc} stop {svc} && {base} --profile {svc} rm -f {svc}"
    if action == "restart":
        return f"{base} --profile {svc} restart {svc}"
    raise OpsError(f"알 수 없는 동작: {action}")


def logs_cmd(svc: str, tail: int) -> str:
    """우리 컨테이너의 최근 로그를 보는 명령. 입력: 서비스 이름, 줄 수."""
    return f"docker logs --tail {int(tail)} {PROJECT}-{_check_service(svc)}"


def status_script(show_all: bool) -> str:
    """상태 확인 스크립트(읽기 전용).

    출력 내용: ① 컨테이너 목록(기본은 oct3- 만, --all 이면 서버 전체) ② compose 에 정의된 서비스
               ③ GPU 별 사용량과 프로세스 ④ 마지막 배포 기록(DEPLOYED)"""
    flt = "" if show_all else f" --filter name=^{PROJECT}-"
    fmt = "table {{.Names}}\\t{{.Status}}\\t{{.Ports}}"
    return "; ".join([
        "echo '== 컨테이너'",
        f"docker ps -a{flt} --format '{fmt}'",
        "echo '== 정의된 서비스(compose)'",
        f"(cd {REMOTE_ROOT}/server 2>/dev/null && docker compose -p {PROJECT} --profile '*' config --services) || echo '(아직 배포 안 됨)'",
        "echo '== GPU'",
        "nvidia-smi --query-gpu=index,memory.used,memory.total,utilization.gpu --format=csv,noheader",
        "nvidia-smi --query-compute-apps=gpu_uuid,process_name,used_memory --format=csv,noheader",
        "echo '== 마지막 배포'",
        f"cat {REMOTE_ROOT}/server/DEPLOYED 2>/dev/null || echo '(기록 없음)'",
    ])


def build_bundle(src: Path, extra: dict[str, Path] | None = None) -> bytes:
    """src 폴더를 tar.gz 바이트로 묶는다. .env · __pycache__ · tests 는 뺀다(비밀값 · 캐시가 서버로 가지 않게).
    extra {이름: 폴더} 는 묶음 안 <이름>/ 아래로 함께 넣는다(서버 호스트가 빌드할 host/ 코드)."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for prefix, root in [("", src), *((f"{k}/", Path(v)) for k, v in (extra or {}).items())]:
            for p in sorted(root.rglob("*")):
                rel = p.relative_to(root)
                if any(part in _EXCLUDE_DIRS for part in rel.parts) or rel.name in _EXCLUDE_FILES:
                    continue
                if p.is_file():
                    tf.add(p, arcname=prefix + rel.as_posix())
    return buf.getvalue()


def push_script(commit: str, who: str, when: str) -> str:
    """서버에서 배포 묶음을 받아 바꿔 끼우는 스크립트. 표준입력으로 tar.gz 를 받는다.

    동작: ① models/ · logs/ · hostdata/(서버 호스트 DB) 를 만든다(이미 있으면 그대로)
          ② server.new/ 에 풀고, 기존 server/.env 를 옮겨 담는다(없으면 .env.example 을 복사)
          ③ server/ → server.prev/, server.new/ → server/ 로 바꿔 끼운다(직전 판 하나를 남김)
          ④ DEPLOYED 에 커밋 · 보낸 사람 · 시각을 쓴다
    models/ · logs/ · hostdata/ 는 지우지 않는다."""
    r = REMOTE_ROOT
    record = f"commit={commit}\\nby={who}\\nat={when}\\n"
    return " && ".join([
        "set -e",
        f"mkdir -p {r}/models {r}/logs {r}/hostdata",
        f"rm -rf {r}/server.new && mkdir -p {r}/server.new",
        f"tar xzf - -C {r}/server.new",
        f"if [ -f {r}/server/.env ]; then cp -p {r}/server/.env {r}/server.new/.env; "
        f"else cp {r}/server.new/.env.example {r}/server.new/.env; fi",
        f"chmod 600 {r}/server.new/.env",
        f"rm -rf {r}/server.prev",
        f"if [ -d {r}/server ]; then mv {r}/server {r}/server.prev; fi",
        f"mv {r}/server.new {r}/server",
        f"cp {r}/server/NOTICE.txt {r}/NOTICE.txt",            # 공용 서버 표식(#12)
        f"printf {shlex.quote(record)} > {r}/server/DEPLOYED",
        f"cat {r}/server/DEPLOYED",
    ])


def check_deployable(head: str, main: str, dirty: bool, allow_unmerged: bool) -> None:
    """배포해도 되는 상태인지 확인한다. 아니면 OpsError.

    규칙: 커밋하지 않은 변경이 있으면 막는다(서버 내용과 커밋이 어긋나므로).
          origin/main 과 다른 커밋이면 막는다(병합본만 배포) — --allow-unmerged 로만 넘긴다."""
    if dirty:
        raise OpsError("server/ 에 커밋하지 않은 변경이 있다. 커밋한 뒤 배포한다.")
    if head != main and not allow_unmerged:
        raise OpsError("지금 커밋이 origin/main 과 다르다. main 병합본만 배포한다(--allow-unmerged 로 무시).")


def pull_script(path: str) -> str:
    """팀 폴더 안의 파일 · 폴더를 tar.gz 로 내보내는 명령. 팀 폴더 밖 경로와 .env 는 막는다."""
    norm = posixpath.normpath(path) if path else ""
    if not path or path.startswith("/") or norm.startswith("..") or norm == ".":
        raise OpsError(f"팀 폴더 안의 상대 경로만 가져올 수 있다: {path!r}")
    if posixpath.basename(norm) == ".env":
        raise OpsError(".env(비밀값)는 가져오지 않는다.")
    return f"tar czf - -C {REMOTE_ROOT} {shlex.quote(norm)}"


def need_mib(size_bytes: int | None) -> int | None:
    """내려받을 크기(바이트)에 10% 여유를 더한 MiB. 크기를 모르면 None."""
    if size_bytes is None:
        return None
    return int(size_bytes / 2**20 * 1.1) + 1


def fetch_script(repo: str, revision: str | None = None, need_mib: int | None = None) -> str:
    """모델을 팀 폴더 models/ 에 내려받는 스크립트(#15).

    입력: repo(Hugging Face 저장소 owner/name), revision(브랜치 · 태그 · 커밋, 선택), need_mib(필요한 디스크, 선택)
    동작: ① 크기를 알면 models/ 디스크 여유를 먼저 확인하고 모자라면 exit 4
          ② 고정한 vLLM 이미지 안의 `hf download` 를 임시 컨테이너(oct3-fetch, --rm)로 돌린다.
             서버에 새 프로그램을 깔지 않고, GPU 도 쓰지 않는다. HF_TOKEN 은 서버 .env 에서 읽는다
    저장소 이름 · revision 은 정해진 글자만 허용한다(셸 명령이 끼어들지 못하게)."""
    if not _REPO_ID.match(repo or "") or ".." in repo:
        raise OpsError(f"Hugging Face 저장소 이름이 아니다: {repo!r} (예: Qwen/Qwen3-8B-AWQ)")
    if revision is not None and (not _REVISION.match(revision) or ".." in revision):
        raise OpsError(f"revision 형식이 아니다: {revision!r}")
    r = REMOTE_ROOT
    steps = [f"mkdir -p {r}/models"]
    if need_mib is not None:
        steps.append(f'AVAIL=$(df --output=avail -m {r}/models | tail -1 | tr -d " "); '
                     f'if [ "$AVAIL" -lt {need_mib} ]; then echo "디스크 여유 ${{AVAIL}}MiB < 필요 {need_mib}MiB — 받지 않음"; exit 4; fi; '
                     f'echo "디스크 여유 ${{AVAIL}}MiB ≥ 필요 {need_mib}MiB"')
    rev = f" --revision {revision}" if revision else ""
    steps.append(f"docker run --rm --name {PROJECT}-fetch -v {r}/models:/root/.cache/huggingface "
                 f"--env-file {r}/server/.env --entrypoint hf {VLLM_IMAGE} download {repo}{rev}")
    return " && ".join(steps)


def models_script() -> str:
    """받아 둔 모델과 크기 목록(읽기 전용). hub/models--owner--name 폴더를 owner/name 으로 보여 준다."""
    return (f"cd {REMOTE_ROOT}/models/hub 2>/dev/null && du -sh models--* 2>/dev/null "
            f"| sed 's#models--##; s#--#/#' || echo '(받아 둔 모델 없음)'")


def watchdog_cron_script(action: str) -> str:
    """crontab 에 감시 줄을 넣거나(install) 빼거나(remove) 보여 준다(status). 우리 표식이 붙은 줄만 다룬다(#16)."""
    keep_others = f"(crontab -l 2>/dev/null | grep -v -F '{WATCHDOG_MARK}')"
    line = f"*/10 * * * * sh {REMOTE_ROOT}/server/watchdog.sh >> {REMOTE_ROOT}/logs/watchdog.cron.log 2>&1 {WATCHDOG_MARK}"
    if action == "install":
        return f"{{ {keep_others}; echo '{line}'; }} | crontab - && crontab -l | grep -F '{WATCHDOG_MARK}'"
    if action == "remove":
        return f"{keep_others} | crontab - && echo '감시 줄을 뺐다'"
    if action == "status":
        return f"crontab -l 2>/dev/null | grep -F '{WATCHDOG_MARK}' || echo '(감시 꺼짐)'"
    raise OpsError(f"알 수 없는 동작: {action} (install · remove · status)")


def monitor_cron_script(action: str) -> str:
    """crontab 에 기록 줄을 넣거나(install) 빼거나(remove) 보여 준다(status). 감시 줄과 표식이 달라 따로 다룬다."""
    keep_others = f"(crontab -l 2>/dev/null | grep -v -F '{MONITOR_MARK}')"
    line = f"*/10 * * * * sh {REMOTE_ROOT}/server/monitor.sh >> {REMOTE_ROOT}/logs/monitor.cron.log 2>&1 {MONITOR_MARK}"
    if action == "install":
        return f"{{ {keep_others}; echo '{line}'; }} | crontab - && crontab -l | grep -F '{MONITOR_MARK}'"
    if action == "remove":
        return f"{keep_others} | crontab - && echo '기록 줄을 뺐다'"
    if action == "status":
        return f"crontab -l 2>/dev/null | grep -F '{MONITOR_MARK}' || echo '(기록 꺼짐)'"
    raise OpsError(f"알 수 없는 동작: {action} (install · remove · status)")


def monitor_fetch_script() -> str:
    """최근 두 달 기록과 경고 마지막 200줄을 한 번에 출력하는 스크립트(읽기 전용). 둘 사이에 나눔 줄을 넣는다."""
    return (f"cd {REMOTE_ROOT}/logs && for f in $(ls gpu-*.jsonl | tail -2); do cat \"$f\"; done; "
            f"echo '{_ALERTS_SEP}'; tail -n 200 monitor-alerts.log || true")


def parse_records(text: str) -> list[dict]:
    """기록 파일 글자 → 기록 목록. JSON 이 아니거나 ts · gpus 가 없는 줄은 건너뛴다(쓰다 끊긴 줄 등)."""
    out = []
    for line in text.splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if isinstance(rec, dict) and "ts" in rec and isinstance(rec.get("gpus"), list):
            out.append(rec)
    return out


def _free(rec: dict, gpu: int) -> int | None:
    return next((g["free"] for g in rec["gpus"] if g.get("i") == gpu), None)


def hourly_summary(recs: list[dict], gpu: int) -> list[dict]:
    """GPU 하나의 여유 메모리를 시간대별로 묶어 최소 · 평균 · 기록 수를 낸다(시각 순서)."""
    groups: dict[str, list[int]] = {}
    for r in recs:
        free = _free(r, gpu)
        if free is not None:
            groups.setdefault(f"{r['ts'][:10]} {r['ts'][11:13]}시", []).append(free)
    return [{"hour": h, "min": min(v), "avg": round(sum(v) / len(v)), "n": len(v)} for h, v in sorted(groups.items())]


def _chart(recs: list[dict], gpu: int, min_free: int) -> str:
    """여유 메모리 꺾은선 SVG. 가로는 기록 순서, 세로는 0 ~ 전체 메모리. 점선은 경고 기준."""
    pts = [(r["ts"], _free(r, gpu)) for r in recs if _free(r, gpu) is not None]
    total = max((g["total"] for r in recs for g in r["gpus"] if g.get("i") == gpu), default=24564)
    w, h, pad = 900, 260, 40
    x = lambda k: pad + (w - 2 * pad) * (k / max(len(pts) - 1, 1))
    y = lambda v: h - pad - (h - 2 * pad) * (v / total)
    line = " ".join(f"{x(k):.1f},{y(v):.1f}" for k, (_, v) in enumerate(pts))
    # f-string 안에서 같은 따옴표를 다시 쓰면 Python 3.11(서버 기본)에서 문법 오류라 밖에서 만든다
    first = html_lib.escape(pts[0][0][:16].replace("T", " "))
    last = html_lib.escape(pts[-1][0][:16].replace("T", " "))
    return (f'<svg viewBox="0 0 {w} {h}" role="img" aria-label="GPU {gpu} 여유 메모리">'
            f'<line x1="{pad}" y1="{y(min_free):.1f}" x2="{w - pad}" y2="{y(min_free):.1f}" class="lim"/>'
            f'<text x="{w - pad}" y="{y(min_free) - 6:.1f}" text-anchor="end" class="lab">경고 기준 {min_free}MiB</text>'
            f'<polyline points="{line}" class="free"/>'
            f'<text x="{pad}" y="{h - 10}" class="lab">{first}</text>'
            f'<text x="{w - pad}" y="{h - 10}" text-anchor="end" class="lab">{last}</text>'
            f'<text x="{pad}" y="{pad - 10}" class="lab">0 ~ {total}MiB</text></svg>')


def render_report(recs: list[dict], alerts: str, gpu: int, min_free: int) -> str:
    """기록 → 사람이 보는 HTML 한 장(외부 파일 · 스크립트 없음). 경고 글은 그대로 보이게 이스케이프한다."""
    esc = html_lib.escape
    head = ("<!doctype html><meta charset='utf-8'><title>oct3 GPU 기록</title><style>"
            "body{font-family:system-ui,sans-serif;margin:24px;max-width:960px;color:#1b1f24;background:#fff}"
            "table{border-collapse:collapse}td,th{border:1px solid #ccd;padding:4px 10px;text-align:right}"
            "svg{width:100%;height:auto;border:1px solid #ccd}.free{fill:none;stroke:#2563eb;stroke-width:2}"
            ".lim{stroke:#dc2626;stroke-dasharray:6 4}.lab{font-size:13px;fill:#555}.low{color:#dc2626;font-weight:700}"
            "pre{background:#f4f5f7;padding:10px;white-space:pre-wrap}</style>")
    if not recs:
        return head + "<h1>oct3 GPU 기록</h1><p>기록이 아직 없다. <code>ops.py monitor install</code> 뒤 10분쯤 기다린다.</p>"
    last = recs[-1]
    rows = "".join(
        f"<tr><td>{esc(r['hour'])}</td><td class='{'low' if r['min'] < min_free else ''}'>{r['min']}</td>"
        f"<td>{r['avg']}</td><td>{r['n']}</td></tr>" for r in hourly_summary(recs, gpu))
    gpus = "".join(f"<tr><td>GPU {g['i']}</td><td>{g['used']}</td><td>{g['free']}</td><td>{g['util']}%</td></tr>"
                   for g in last["gpus"])
    oct3 = ", ".join(f"{esc(k)}={esc(v)}" for k, v in last.get("oct3", {}).items()) or "(없음)"
    ram = last.get("ram", {})
    return head + (
        f"<h1>oct3 GPU 기록</h1><p>기록 {len(recs)}개 · {esc(recs[0]['ts'][:16].replace('T', ' '))} ~ {esc(last['ts'][:16].replace('T', ' '))} · "
        f"지켜보는 GPU {gpu} · 경고 기준 {min_free}MiB</p>"
        f"<h2>GPU {gpu} 여유 메모리(MiB)</h2>{_chart(recs, gpu, min_free)}"
        f"<h2>마지막 기록 ({esc(last['ts'][:16].replace('T', ' '))})</h2>"
        f"<table><tr><th>GPU</th><th>사용 MiB</th><th>여유 MiB</th><th>사용률</th></tr>{gpus}</table>"
        f"<p>서버 RAM 가용 {ram.get('avail_mib', '?')} / {ram.get('total_mib', '?')}MiB · 우리 컨테이너: {oct3}</p>"
        f"<h2>시간대별 GPU {gpu} 여유(MiB)</h2>"
        f"<table><tr><th>시간</th><th>최소</th><th>평균</th><th>기록 수</th></tr>{rows}</table>"
        f"<h2>경고(최근 200줄)</h2><pre>{esc(alerts.strip()) or '(없음)'}</pre>")


def hf_size(repo: str, revision: str | None = None) -> int | None:
    """Hugging Face API 로 저장소 파일 크기 합계(바이트)를 구한다. 실패하면 None(디스크 확인만 건너뜀)."""
    url = f"https://huggingface.co/api/models/{repo}" + (f"/revision/{revision}" if revision else "") + "?blobs=true"
    try:
        with urllib.request.urlopen(url, timeout=15) as r:
            data = json.loads(r.read().decode("utf-8"))
        return sum(s.get("size") or 0 for s in data.get("siblings", [])) or None
    except Exception:
        return None


def tunnel_args(svc: str, host: str) -> list[str]:
    """ssh 터널 인자. 내 PC localhost:<포트> → 서버 127.0.0.1:<포트>(서비스는 서버 밖으로 열지 않는다)."""
    port = SERVICES[_check_service(svc)]
    return ["ssh", "-N", "-L", f"{port}:127.0.0.1:{port}", host]


# ---------- 실행(ssh · git 호출) ----------

def _host() -> str:
    return os.environ.get("OCT3_SSH_HOST", "wanted-server")


def _ssh(script: str, dry: bool, stdin: bytes | None = None, capture: bool = False):
    """서버에서 script 를 실행한다. dry 면 출력만 한다."""
    if dry:
        print(f"[dry-run] ssh {_host()} {shlex.quote(script)}")
        return b""
    run = subprocess.run(["ssh", _host(), script], input=stdin,
                         stdout=subprocess.PIPE if capture else None, check=False)
    if run.returncode != 0:
        raise OpsError(f"원격 명령 실패(종료 코드 {run.returncode})")
    return run.stdout or b""


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=REPO_DIR, capture_output=True, text=True, check=True).stdout.strip()


def cmd_push(allow_unmerged: bool, dry: bool) -> None:
    """배포 전 확인 → 묶기 → 전송 → 바꿔 끼우기."""
    subprocess.run(["git", "fetch", "-q", "origin", "main"], cwd=REPO_DIR, check=False)
    head = _git("rev-parse", "HEAD")
    main = _git("rev-parse", "origin/main")
    dirty = bool(_git("status", "--porcelain", "--", "server", "host"))
    check_deployable(head, main, dirty, allow_unmerged)
    who = _git("config", "user.name") or os.environ.get("USERNAME", "unknown")
    when = datetime.now().astimezone().isoformat(timespec="seconds")
    bundle = build_bundle(SERVER_DIR, extra={"host": REPO_DIR / "host"})   # 서버 호스트가 빌드할 코드
    print(f"배포: {head[:7]} · {who} · 묶음 {len(bundle) // 1024}KB")
    _ssh(push_script(head[:7], who, when), dry, stdin=bundle)


def cmd_pull(path: str, out: Path, dry: bool) -> None:
    """서버 파일을 out 폴더 아래(같은 상대 경로)로 가져온다."""
    data = _ssh(pull_script(path), dry, capture=True)
    if dry:
        return
    out.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
        tf.extractall(out, filter="data")
    print(f"가져옴: {out / path}")


def cmd_monitor_report(days: int, gpu: int, min_free: int, open_it: bool, dry: bool) -> None:
    """서버 기록을 받아 server_pull/monitor/ 에 원본(gpu.jsonl · alerts.log)과 report.html 을 쓴다.
    원본도 남기는 것은, 사람이 «이상하다»고 할 때 에이전트가 같은 파일을 읽어 보게 하려는 것이다."""
    data = _ssh(monitor_fetch_script(), dry, capture=True)
    if dry:
        return
    text = data.decode("utf-8", errors="replace")
    records_text, _, alerts = text.partition(_ALERTS_SEP)
    since = datetime.now().astimezone() - timedelta(days=days)
    recs = [r for r in parse_records(records_text) if datetime.fromisoformat(r["ts"]) >= since]
    out = REPO_DIR / "server_pull" / "monitor"
    out.mkdir(parents=True, exist_ok=True)
    (out / "gpu.jsonl").write_text(records_text, encoding="utf-8")
    (out / "alerts.log").write_text(alerts.strip() + "\n", encoding="utf-8")
    report = out / "report.html"
    report.write_text(render_report(recs, alerts, gpu, min_free), encoding="utf-8")
    print(f"기록 {len(recs)}개(최근 {days}일) → {report}")
    if open_it:
        webbrowser.open(report.as_uri())


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="oct3 서버 운영 도구")
    p.add_argument("--dry-run", action="store_true", help="실행하지 않고 보낼 명령만 출력")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("status"); s.add_argument("--all", action="store_true")
    upp = sub.add_parser("up"); upp.add_argument("service")
    upp.add_argument("--force", action="store_true", help="GPU 여유 확인을 건너뛴다")
    sub.add_parser("restart").add_argument("service")
    sub.add_parser("down").add_argument("service", nargs="?")
    lg = sub.add_parser("logs"); lg.add_argument("service"); lg.add_argument("-n", type=int, default=200)
    ps = sub.add_parser("push"); ps.add_argument("--allow-unmerged", action="store_true")
    pl = sub.add_parser("pull"); pl.add_argument("path"); pl.add_argument("-o", type=Path, default=REPO_DIR / "server_pull")
    sub.add_parser("tunnel").add_argument("service")
    ft = sub.add_parser("fetch"); ft.add_argument("repo"); ft.add_argument("--revision")
    sub.add_parser("models")
    sub.add_parser("watchdog").add_argument("action", choices=["install", "remove", "status"])
    mo = sub.add_parser("monitor"); mo.add_argument("action", choices=["install", "remove", "status", "report"])
    mo.add_argument("--days", type=int, default=7, help="report: 최근 며칠을 볼지")
    mo.add_argument("--gpu", type=int, default=1, help="report: 지켜볼 GPU 번호")
    mo.add_argument("--min-free", type=int, default=MONITOR_MIN_FREE_MIB, help="report: 경고 기준(MiB)")
    mo.add_argument("--no-open", action="store_true", help="report: 브라우저로 열지 않는다")
    a = p.parse_args(argv)

    for stream in (sys.stdout, sys.stderr):        # Windows 콘솔에서도 한글이 깨지지 않게
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        if a.cmd == "status":
            _ssh(status_script(a.all), a.dry_run)
        elif a.cmd in ("up", "down", "restart"):
            _ssh(compose_cmd(a.cmd, a.service, force=getattr(a, "force", False)), a.dry_run)
        elif a.cmd == "logs":
            _ssh(logs_cmd(a.service, a.n), a.dry_run)
        elif a.cmd == "push":
            cmd_push(a.allow_unmerged, a.dry_run)
        elif a.cmd == "pull":
            cmd_pull(a.path, a.o, a.dry_run)
        elif a.cmd == "fetch":
            fetch_script(a.repo, a.revision)        # 저장소 이름 검사를 먼저 한다(잘못된 이름이면 네트워크 전에 멈춤)
            size = hf_size(a.repo, a.revision)
            print(f"{a.repo}: " + (f"약 {size / 1e9:.1f}GB" if size else "크기 확인 실패(디스크 확인 생략)"))
            _ssh(fetch_script(a.repo, a.revision, need_mib(size)), a.dry_run)
        elif a.cmd == "models":
            _ssh(models_script(), a.dry_run)
        elif a.cmd == "watchdog":
            _ssh(watchdog_cron_script(a.action), a.dry_run)
        elif a.cmd == "monitor" and a.action == "report":
            cmd_monitor_report(a.days, a.gpu, a.min_free, not a.no_open, a.dry_run)
        elif a.cmd == "monitor":
            _ssh(monitor_cron_script(a.action), a.dry_run)
        elif a.cmd == "tunnel":
            args = tunnel_args(a.service, _host())
            print(f"localhost:{SERVICES[a.service]} → 서버 {a.service}. 끊으려면 Ctrl+C")
            if a.dry_run:
                print("[dry-run]", " ".join(args))
            else:
                subprocess.run(args, check=False)
    except OpsError as e:
        print(f"오류: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
