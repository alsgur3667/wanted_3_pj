"""GPU · RAM 기록(monitor.sh)과 보고서(ops.py monitor) 시험. 서버 · 네트워크를 부르지 않는다."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

import ops

SERVER_DIR = Path(__file__).resolve().parent.parent
BASH = shutil.which("bash")

GPUS = "0, GPU-aaa, 19645, 4438, 24564, 0\n1, GPU-bbb, 103, 23972, 24564, 0\n"
APPS = "GPU-aaa, 1087558, 19622\n"
MEMINFO = "MemTotal:       65000000 kB\nMemFree:        24000000 kB\nMemAvailable:   55000000 kB\n"


def _run_monitor(tmp_path, gpus=GPUS, apps=APPS, env_text="", containers="oct3-llm=running\n"):
    """가짜 nvidia-smi · docker · meminfo 로 monitor.sh 를 돌린다. 반환: (기록 줄 목록, 경고 로그, logs 폴더)."""
    root = tmp_path / "team"
    (root / "server").mkdir(parents=True)
    (root / "logs").mkdir()
    (root / "server" / ".env").write_text(env_text, encoding="utf-8")
    shutil.copy(SERVER_DIR / "monitor.sh", root / "server" / "monitor.sh")
    bin_dir = tmp_path / "bin"; bin_dir.mkdir()
    (tmp_path / "gpus.csv").write_text(gpus, encoding="utf-8", newline="\n")
    (tmp_path / "apps.csv").write_text(apps, encoding="utf-8", newline="\n")
    (tmp_path / "ps.txt").write_text(containers, encoding="utf-8", newline="\n")
    (tmp_path / "meminfo").write_text(MEMINFO, encoding="utf-8", newline="\n")
    fakes = {
        "nvidia-smi": f'case "$*" in *compute-apps*) cat "{(tmp_path / "apps.csv").as_posix()}";; '
                      f'*) cat "{(tmp_path / "gpus.csv").as_posix()}";; esac\n',
        "docker": f'cat "{(tmp_path / "ps.txt").as_posix()}"\n',
    }
    for name, body in fakes.items():
        (bin_dir / name).write_text("#!/bin/sh\n" + body, encoding="utf-8", newline="\n")
        (bin_dir / name).chmod(0o755)
    env = {"PATH": f"{bin_dir.as_posix()}:/usr/bin:/bin", "OCT3_ROOT": root.as_posix(),
           "OCT3_MEMINFO": (tmp_path / "meminfo").as_posix()}
    subprocess.run([BASH, (root / "server" / "monitor.sh").as_posix()], env=env, check=True, timeout=30)
    logs = root / "logs"
    lines = [l for f in sorted(logs.glob("gpu-*.jsonl")) for l in f.read_text(encoding="utf-8").splitlines()]
    alert = logs / "monitor-alerts.log"
    return lines, (alert.read_text(encoding="utf-8") if alert.exists() else ""), logs


# ---------- monitor.sh: 10분마다 한 줄 기록 ----------

@pytest.mark.skipif(BASH is None, reason="bash 없음")
def test_monitor_writes_one_json_line_with_gpus_procs_ram_containers(tmp_path):
    lines, _, _ = _run_monitor(tmp_path)
    assert len(lines) == 1
    rec = json.loads(lines[0])
    assert rec["gpus"][1] == {"i": 1, "uuid": "GPU-bbb", "used": 103, "free": 23972, "total": 24564, "util": 0,
                              "power_w": None, "temp_c": None}   # 전력 · 온도 칸이 없는 출력이면 null
    assert rec["procs"] == [{"uuid": "GPU-aaa", "pid": 1087558, "mib": 19622}]   # 이름 · 명령은 남기지 않는다
    assert rec["ram"] == {"total_mib": 63476, "avail_mib": 53710}
    assert rec["oct3"] == {"oct3-llm": "running"}
    assert rec["ts"][:2] == "20" and "T" in rec["ts"]



@pytest.mark.skipif(BASH is None, reason="bash 없음")
def test_monitor_records_gpu_power_and_temperature(tmp_path):
    """전력(W) · 온도(°C)도 남긴다. 10/22 서버가 GPU 두 장 동시 최대 부하 직후 꺼져, 전력을 볼 수 있어야 한다."""
    gpus = "0, GPU-aaa, 19645, 4438, 24564, 100, 412.37, 71\n1, GPU-bbb, 103, 23972, 24564, 0, 13.02, 33\n"
    lines, _, _ = _run_monitor(tmp_path, gpus=gpus)
    rec = json.loads(lines[0])
    assert rec["gpus"][0]["power_w"] == 412.37 and rec["gpus"][0]["temp_c"] == 71
    assert rec["gpus"][1]["power_w"] == 13.02 and rec["gpus"][1]["temp_c"] == 33
    assert rec["gpus"][0]["util"] == 100


@pytest.mark.skipif(BASH is None, reason="bash 없음")
def test_monitor_writes_null_when_power_is_not_available(tmp_path):
    """nvidia-smi가 [N/A]를 주거나 칸이 없으면(옛 드라이버) null 로 남기고 줄은 깨지지 않는다."""
    gpus = "0, GPU-aaa, 19645, 4438, 24564, 0, [N/A], [N/A]\n1, GPU-bbb, 103, 23972, 24564, 0\n"
    lines, _, _ = _run_monitor(tmp_path, gpus=gpus)
    rec = json.loads(lines[0])
    assert rec["gpus"][0]["power_w"] is None and rec["gpus"][0]["temp_c"] is None
    assert rec["gpus"][1]["power_w"] is None and rec["gpus"][1]["free"] == 23972

@pytest.mark.skipif(BASH is None, reason="bash 없음")
def test_monitor_handles_no_gpu_processes_and_no_containers(tmp_path):
    lines, _, _ = _run_monitor(tmp_path, apps="", containers="")
    rec = json.loads(lines[0])
    assert rec["procs"] == [] and rec["oct3"] == {}


@pytest.mark.skipif(BASH is None, reason="bash 없음")
def test_monitor_alerts_when_watched_gpu_free_is_below_threshold(tmp_path):
    _, alert, _ = _run_monitor(tmp_path, env_text="OCT3_GPU=0\nMONITOR_MIN_FREE_MIB=14000\n")
    assert "GPU 0" in alert and "4438" in alert and "14000" in alert


@pytest.mark.skipif(BASH is None, reason="bash 없음")
def test_monitor_stays_quiet_when_free_is_enough(tmp_path):
    _, alert, _ = _run_monitor(tmp_path)                        # 기본: GPU 1, 기준 14000MiB
    assert alert == ""


def test_monitor_script_only_deletes_its_own_old_logs():
    text = (SERVER_DIR / "monitor.sh").read_text(encoding="utf-8")
    assert "-name 'gpu-*.jsonl'" in text and "-mtime +62" in text
    for word in ("rm -rf", "docker compose", "docker stop", "docker rm"):
        assert word not in text                                  # 기록만 한다. 아무것도 바꾸지 않는다


# ---------- cron 줄 ----------

def test_monitor_cron_only_touches_our_line():
    s = ops.monitor_cron_script("install")
    assert ops.MONITOR_MARK in s and "grep -v -F" in s
    assert "*/10 * * * *" in s and f"{ops.REMOTE_ROOT}/server/monitor.sh" in s
    r = ops.monitor_cron_script("remove")
    assert "grep -v -F" in r and ops.MONITOR_MARK in r and "monitor.sh >>" not in r
    assert "crontab -r" not in s + r
    assert ops.MONITOR_MARK != ops.WATCHDOG_MARK                 # 감시 줄과 따로 넣고 뺀다
    with pytest.raises(ops.OpsError):
        ops.monitor_cron_script("purge")


def test_monitor_fetch_script_is_read_only():
    s = ops.monitor_fetch_script()
    assert f"{ops.REMOTE_ROOT}/logs" in s and "gpu-*.jsonl" in s and "monitor-alerts.log" in s
    for word in ("rm ", "docker", "mv ", ">"):
        assert word not in s


# ---------- 보고서(내 PC) ----------

def _rec(ts, free1, free0=4438):
    return json.dumps({"ts": ts, "gpus": [{"i": 0, "uuid": "GPU-aaa", "used": 0, "free": free0, "total": 24564, "util": 0},
                                          {"i": 1, "uuid": "GPU-bbb", "used": 0, "free": free1, "total": 24564, "util": 5}],
                       "procs": [], "ram": {"total_mib": 63476, "avail_mib": 53710}, "oct3": {}})


def test_parse_records_skips_broken_lines():
    text = "\n".join([_rec("2026-10-21T16:00:00+09:00", 20000), "{깨진 줄", "", _rec("2026-10-21T16:10:00+09:00", 21000)])
    recs = ops.parse_records(text)
    assert [r["ts"][11:16] for r in recs] == ["16:00", "16:10"]


def test_hourly_summary_gives_min_and_avg_free_for_one_gpu():
    recs = ops.parse_records("\n".join([
        _rec("2026-10-21T16:00:00+09:00", 20000), _rec("2026-10-21T16:30:00+09:00", 10000),
        _rec("2026-10-21T17:00:00+09:00", 23000)]))
    rows = ops.hourly_summary(recs, gpu=1)
    assert rows == [{"hour": "2026-10-21 16시", "min": 10000, "avg": 15000, "n": 2},
                    {"hour": "2026-10-21 17시", "min": 23000, "avg": 23000, "n": 1}]


def test_render_report_has_chart_numbers_and_escaped_alerts():
    recs = ops.parse_records(_rec("2026-10-21T16:00:00+09:00", 20000))
    html = ops.render_report(recs, alerts="2026-10-21 16:00:00 경고 <b>GPU 1</b>\n", gpu=1, min_free=14000)
    assert "<svg" in html and "20000" in html and "14000" in html
    assert "&lt;b&gt;GPU 1&lt;/b&gt;" in html and "<b>GPU 1</b>" not in html


def test_render_report_without_records_says_so():
    assert "기록이 아직 없다" in ops.render_report([], alerts="", gpu=1, min_free=14000)
