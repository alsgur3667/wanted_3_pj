"""#15 모델 내려받기 · 목록, #16 감시 스크립트 시험. 서버 · 네트워크를 부르지 않는다."""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

import ops

SERVER_DIR = Path(__file__).resolve().parent.parent


# ---------- #15 fetch · models ----------

def test_ops_image_matches_compose_default():
    text = (SERVER_DIR / "compose.yml").read_text(encoding="utf-8")
    assert f"${{VLLM_IMAGE:-{ops.VLLM_IMAGE}}}" in text      # 받을 때도 띄울 때와 같은 이미지


@pytest.mark.parametrize("bad", ["a;rm -rf /", "../x", "noslash", "a/b c", "a/b`id`", "$(x)/y", "a/../b", ""])
def test_fetch_rejects_unsafe_repo_ids(bad):
    with pytest.raises(ops.OpsError):
        ops.fetch_script(bad)


def test_fetch_script_runs_hf_in_pinned_image_into_team_models():
    s = ops.fetch_script("Qwen/Qwen3-8B-AWQ")
    root = ops.REMOTE_ROOT
    assert f"-v {root}/models:/root/.cache/huggingface" in s
    assert f"--env-file {root}/server/.env" in s                # HF_TOKEN 은 서버 .env 에서
    assert f"--entrypoint hf {ops.VLLM_IMAGE} download Qwen/Qwen3-8B-AWQ" in s
    assert "--name oct3-fetch" in s and "--rm" in s
    assert "--gpus" not in s                                    # 받기에는 GPU 가 필요 없다


def test_fetch_script_checks_disk_when_size_known():
    s = ops.fetch_script("Qwen/Qwen3-8B-AWQ", need_mib=7000)
    assert "df" in s and "7000" in s and "exit 4" in s
    assert s.index("df") < s.index("docker run")


def test_fetch_script_without_size_skips_disk_check():
    assert "exit 4" not in ops.fetch_script("Qwen/Qwen3-8B-AWQ")


def test_fetch_revision_is_validated_and_passed():
    assert "--revision v1.0" in ops.fetch_script("a/b", revision="v1.0")
    with pytest.raises(ops.OpsError):
        ops.fetch_script("a/b", revision="main; rm -rf /")


def test_models_script_is_read_only():
    s = ops.models_script()
    assert "du -sh" in s and f"{ops.REMOTE_ROOT}/models" in s
    for word in ("rm ", "docker", "mv "):
        assert word not in s


def test_need_mib_adds_margin():
    assert ops.need_mib(6_100_000_000) == int(6_100_000_000 / 2**20 * 1.1) + 1
    assert ops.need_mib(None) is None


# ---------- #16 watchdog ----------

def test_always_on_starts_empty():
    lines = [l for l in (SERVER_DIR / "ALWAYS_ON").read_text(encoding="utf-8").splitlines()
             if l.strip() and not l.lstrip().startswith("#")]
    assert lines == []                                          # 서비스를 띄우기 전에는 감시할 것이 없다


def test_watchdog_install_only_touches_our_line():
    s = ops.watchdog_cron_script("install")
    assert ops.WATCHDOG_MARK in s and "grep -v -F" in s
    assert "*/10 * * * *" in s and f"{ops.REMOTE_ROOT}/server/watchdog.sh" in s
    r = ops.watchdog_cron_script("remove")
    assert "grep -v -F" in r and ops.WATCHDOG_MARK in r and "watchdog.sh >>" not in r
    assert "crontab -r" not in s + r                            # 다른 사람 · 다른 프로젝트 줄을 지우지 않는다
    with pytest.raises(ops.OpsError):
        ops.watchdog_cron_script("purge")


BASH = shutil.which("bash")


def _run_watchdog(tmp_path, always_on, running):
    """가짜 docker 로 watchdog.sh 를 돌린다. running: {컨테이너: 'true'|'false'}. 반환: docker 호출 기록 · 로그."""
    root = tmp_path / "team"
    (root / "server").mkdir(parents=True)
    (root / "logs").mkdir()
    (root / "server" / "ALWAYS_ON").write_text(always_on, encoding="utf-8")
    shutil.copy(SERVER_DIR / "watchdog.sh", root / "server" / "watchdog.sh")
    bin_dir = tmp_path / "bin"; bin_dir.mkdir()
    calls = tmp_path / "calls.txt"
    cases = "".join(f'  *"{name}"*) echo {state};;\n' for name, state in running.items())
    fake = (
        "#!/bin/sh\n"
        f'echo "$*" >> "{calls.as_posix()}"\n'
        'if [ "$1" = "inspect" ]; then\n'
        '  case "$*" in\n' + cases + '  *) exit 1;;\n  esac\nfi\nexit 0\n'
    )
    (bin_dir / "docker").write_text(fake, encoding="utf-8", newline="\n")
    (bin_dir / "docker").chmod(0o755)
    env = {"PATH": f"{bin_dir.as_posix()}:/usr/bin:/bin", "OCT3_ROOT": root.as_posix()}
    subprocess.run([BASH, (root / "server" / "watchdog.sh").as_posix()], env=env, check=True, timeout=30)
    log = (root / "logs" / "watchdog.log")
    return (calls.read_text() if calls.exists() else ""), (log.read_text(encoding="utf-8") if log.exists() else "")


@pytest.mark.skipif(BASH is None, reason="bash 없음")
def test_watchdog_restarts_stopped_service(tmp_path):
    calls, log = _run_watchdog(tmp_path, "llm\n", {"oct3-llm": "false"})
    assert "compose -p oct3 --profile llm up -d llm" in calls
    assert "llm" in log and "다시 띄움" in log


@pytest.mark.skipif(BASH is None, reason="bash 없음")
def test_watchdog_leaves_running_service_alone(tmp_path):
    calls, log = _run_watchdog(tmp_path, "# 주석\nembed\n", {"oct3-embed": "true"})
    assert "up -d" not in calls and log == ""


@pytest.mark.skipif(BASH is None, reason="bash 없음")
def test_watchdog_ignores_names_outside_our_services(tmp_path):
    calls, log = _run_watchdog(tmp_path, "junho-musinsa-api\n", {})
    assert "up -d" not in calls and "inspect" not in calls
    assert "무시" in log
