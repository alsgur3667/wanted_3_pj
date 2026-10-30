"""server/ops.py 시험.

ssh 를 실제로 부르지 않는다. 도구가 «어떤 원격 명령을 만드는지»와 보호 규칙만 검사한다.
"""

import io
import re
import tarfile
from pathlib import Path

import pytest

import ops

SERVER_DIR = Path(__file__).resolve().parent.parent
REPO = SERVER_DIR.parent


# ---------- 서비스 이름 · 보호 규칙 ----------

def test_services_match_compose_file():
    # compose.yml 의 서비스 이름과 ops.SERVICES 가 어긋나면 켜고 끄기가 엉뚱하게 된다
    text = (SERVER_DIR / "compose.yml").read_text(encoding="utf-8")
    block = text.split("\nservices:\n", 1)[1].split("\nnetworks:\n", 1)[0]   # services 절만
    names = set(re.findall(r"^  ([a-z][a-z0-9-]*):\s*$", block, flags=re.M))
    assert names == set(ops.SERVICES)


def test_every_service_has_prefixed_container_and_local_port():
    text = (SERVER_DIR / "compose.yml").read_text(encoding="utf-8")
    for svc, port in ops.SERVICES.items():
        assert f"container_name: oct3-{svc}" in text
        assert f"127.0.0.1:${{OCT3_{svc.upper()}_PORT:-{port}}}" in text   # 서버 밖으로 열지 않는다


def test_compose_cmd_rejects_unknown_service():
    with pytest.raises(ops.OpsError):
        ops.compose_cmd("up", "junho-supabase-db")


def test_compose_cmd_only_touches_our_project():
    cmd = ops.compose_cmd("up", "llm")
    assert f"cd {ops.REMOTE_ROOT}/server" in cmd
    assert "docker compose -p oct3 --profile llm up -d --build llm" in cmd


def test_compose_down_all_stays_in_project():
    cmd = ops.compose_cmd("down", None)
    assert "docker compose -p oct3 --profile '*' down" in cmd
    assert "docker rm" not in cmd and "prune" not in cmd


def test_logs_cmd_uses_prefixed_container():
    assert ops.logs_cmd("embed", 50) == "docker logs --tail 50 oct3-embed"
    with pytest.raises(ops.OpsError):
        ops.logs_cmd("vllm-exercise", 50)


# ---------- 상태 ----------

def test_status_script_filters_our_containers_by_default():
    script = ops.status_script(show_all=False)
    assert "--filter name=^oct3-" in script
    assert "DEPLOYED" in script and "nvidia-smi" in script


def test_status_all_is_read_only():
    script = ops.status_script(show_all=True)
    assert "docker ps -a" in script
    for word in ("stop", "rm ", "kill", "prune", " up ", "down"):
        assert word not in script


# ---------- 배포 묶음 ----------

def _names(bundle: bytes) -> set[str]:
    with tarfile.open(fileobj=io.BytesIO(bundle), mode="r:gz") as tf:
        return {m.name for m in tf.getmembers()}


def test_bundle_excludes_secrets_caches_and_tests(tmp_path):
    (tmp_path / "compose.yml").write_text("services: {}\n")
    (tmp_path / ".env").write_text("HF_TOKEN=secret\n")
    (tmp_path / ".env.example").write_text("HF_TOKEN=\n")
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "ops.cpython-311.pyc").write_bytes(b"x")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_ops.py").write_text("")
    names = _names(ops.build_bundle(tmp_path))
    assert "compose.yml" in names and ".env.example" in names
    assert ".env" not in names
    assert not any("__pycache__" in n or n.startswith("tests") for n in names)


def test_push_script_keeps_env_and_models_and_records_deploy():
    script = ops.push_script("abc1234", "Junho Park", "2026-10-19T12:00:00+09:00")
    root = ops.REMOTE_ROOT
    # 새 폴더에 풀고, 서버의 .env 를 옮겨 담은 뒤 바꿔 끼운다
    assert f"mkdir -p {root}/models {root}/logs" in script
    assert f"tar xzf - -C {root}/server.new" in script
    assert f"cp -p {root}/server/.env {root}/server.new/.env" in script
    assert "DEPLOYED" in script and "abc1234" in script and "Junho Park" in script
    assert f"rm -rf {root}/models" not in script and f"rm -rf {root}/logs" not in script


# ---------- 배포 전 확인 ----------

def test_check_deployable_refuses_dirty_tree():
    with pytest.raises(ops.OpsError, match="커밋"):
        ops.check_deployable(head="a" * 40, main="a" * 40, dirty=True, allow_unmerged=False)


def test_check_deployable_refuses_unmerged_commit():
    with pytest.raises(ops.OpsError, match="main"):
        ops.check_deployable(head="a" * 40, main="b" * 40, dirty=False, allow_unmerged=False)


def test_check_deployable_allows_main_or_explicit_override():
    ops.check_deployable(head="a" * 40, main="a" * 40, dirty=False, allow_unmerged=False)
    ops.check_deployable(head="a" * 40, main="b" * 40, dirty=False, allow_unmerged=True)


# ---------- 가져오기 · 터널 ----------

@pytest.mark.parametrize("bad", ["../secret", "/etc/passwd", "server/../../x", "", "server/.env"])
def test_pull_rejects_paths_outside_team_folder_and_secrets(bad):
    with pytest.raises(ops.OpsError):
        ops.pull_script(bad)


def test_pull_script_tars_relative_path():
    assert ops.pull_script("logs/llm.log") == f"tar czf - -C {ops.REMOTE_ROOT} logs/llm.log"


def test_tunnel_args_forward_local_port_to_server_loopback():
    args = ops.tunnel_args("gateway", host="wanted-server")
    assert args == ["ssh", "-N", "-L", "8210:127.0.0.1:8210", "wanted-server"]
    with pytest.raises(ops.OpsError):
        ops.tunnel_args("grafana", host="wanted-server")


# ---------- #10 켜기 전 GPU 여유 확인 ----------

def test_up_checks_gpu_before_starting():
    cmd = ops.compose_cmd("up", "llm")
    guard = cmd.index("nvidia-smi")
    assert guard < cmd.index("up -d --build llm")                   # 확인이 먼저, 켜기는 나중
    assert "LLM_GPU_UTIL" in cmd and "OCT3_GPU" in cmd and "memory.free" in cmd


def test_up_force_skips_gpu_check():
    assert "nvidia-smi" not in ops.compose_cmd("up", "llm", force=True)


def test_gpu_guard_uses_ratio_for_stt():
    # stt 도 vLLM(Whisper) 이라 «비율 × 전체»로 잡는다
    script = ops.gpu_guard_script("stt")
    assert "STT_GPU_UTIL" in script and "STT_NEED_MIB" not in script


def test_compose_stt_uses_vllm_whisper():
    import yaml

    compose = yaml.safe_load((SERVER_DIR / "compose.yml").read_text(encoding="utf-8"))
    stt, llm, host = compose["services"]["stt"], compose["services"]["llm"], compose["services"]["host"]
    assert stt["image"] == "${STT_IMAGE:-" + llm["image"] + "}"   # 기본은 llm 과 같은 vLLM, speaches 로 바꿀 자리
    assert "${STT_MODEL:-openai/whisper-large-v3-turbo}" in stt["command"]
    assert "--gpu-memory-utilization ${STT_GPU_UTIL:-0.15}" in stt["command"]
    assert "--max-model-len 448" in stt["command"]
    assert host["environment"]["STT_BASE_URL"] == "${HOST_STT_BASE_URL:-http://stt:8000/v1}"
    assert host["environment"]["STT_MODEL"] == "${HOST_STT_MODEL:-${STT_MODEL:-openai/whisper-large-v3-turbo}}"


def test_gpu_guard_stops_with_numbers_when_short():
    script = ops.gpu_guard_script("embed")
    assert "EMBED_GPU_UTIL" in script
    assert "exit 3" in script and "MiB" in script


def test_gateway_keeps_the_old_llm_port_and_llm_moves_behind_it():
    """호스트는 지금처럼 8210에 붙고, 그 앞에서 게이트웨이가 호출을 기록한다. vLLM 직결은 8211(디버깅용)."""
    assert ops.SERVICES["gateway"] == 8210 and ops.SERVICES["llm"] == 8211
    text = (SERVER_DIR / "compose.yml").read_text(encoding="utf-8")
    gateway = text.split("\n  gateway:\n", 1)[1].split("\n\n", 1)[0]
    assert "GATEWAY_UPSTREAM: http://llm:8000" in gateway and "../logs:/logs" in gateway
    assert "*gpu" not in gateway                                # GPU를 잡지 않는다


def test_dashboard_reads_logs_and_gateway_without_gpu():
    """대시보드(8240)는 앱과 따로 뜨고, 기록 폴더와 게이트웨이만 본다. GPU · 서버 .env 를 받지 않는다."""
    assert ops.SERVICES["dashboard"] == 8240
    text = (SERVER_DIR / "compose.yml").read_text(encoding="utf-8")
    dash = text.split("\n  dashboard:\n", 1)[1].split("\n\n", 1)[0]
    assert "build: ./dashboard" in dash and "../logs:/logs" in dash
    assert "DASH_GATEWAY: http://gateway:8000" in dash and "env_file: []" in dash
    assert "*gpu" not in dash and 'user: "${OCT3_UID:-1000}' in dash
    assert (SERVER_DIR / "dashboard" / "Dockerfile").exists()
    assert ops.tunnel_args("dashboard", host="wanted-server")[3] == "8240:127.0.0.1:8240"


def test_gateway_up_does_not_check_gpu():
    cmd = ops.compose_cmd("up", "gateway")
    assert "nvidia-smi" not in cmd and "--profile gateway up -d --build gateway" in cmd


def test_up_rebuilds_the_image_after_push():
    """push 로 코드를 바꾼 뒤 up 이 예전 이미지를 그대로 쓰지 않게(10/30 게이트웨이 POST /log 404)."""
    for svc in ("gateway", "host", "dashboard", "llm"):
        assert f"up -d --build {svc}" in ops.compose_cmd("up", svc, force=True)


def test_llm_runs_with_prefix_caching_and_a_concurrency_limit():
    """동시 요청 지연 대책(#79): 같은 지시문 재사용, 동시 처리 상한은 설정으로."""
    text = (SERVER_DIR / "compose.yml").read_text(encoding="utf-8")
    llm = text.split("\n  llm:\n", 1)[1].split("\n\n", 1)[0]
    assert "--enable-prefix-caching" in llm and "--max-num-seqs ${LLM_MAX_SEQS:-" in llm


def test_restart_and_down_do_not_check_gpu():
    assert "nvidia-smi" not in ops.compose_cmd("restart", "llm")
    assert "nvidia-smi" not in ops.compose_cmd("down", "llm")


# ---------- #11 이미지 고정 ----------

def test_vllm_image_is_pinned_by_digest():
    text = (SERVER_DIR / "compose.yml").read_text(encoding="utf-8")
    images = re.findall(r"image: \$\{VLLM_IMAGE:-([^}]+)\}", text)
    assert len(images) == 3 and all("@sha256:" in i for i in images)
    assert len(set(images)) == 1                               # 세 서비스가 같은 이미지


def test_env_example_does_not_override_pinned_image():
    env = (SERVER_DIR / ".env.example").read_text(encoding="utf-8")
    assert not re.search(r"^VLLM_IMAGE=", env, flags=re.M)


# ---------- #12 공용 서버 표식 ----------

def test_containers_carry_owner_labels():
    text = (SERVER_DIR / "compose.yml").read_text(encoding="utf-8")
    common = text.split("x-common:", 1)[1].split("\nx-gpu:", 1)[0]
    assert "labels:" in common and "oct3.team" in common and "oct3.manage" in common


def test_push_places_notice_in_team_folder():
    assert (SERVER_DIR / "NOTICE.txt").is_file()
    script = ops.push_script("abc1234", "Junho Park", "2026-10-19T12:00:00+09:00")
    assert f"cp {ops.REMOTE_ROOT}/server/NOTICE.txt {ops.REMOTE_ROOT}/NOTICE.txt" in script


# ---------- 서버 호스트(계획 2026-10-23 작업 12) ----------

def test_bundle_carries_host_code_under_host_without_secrets_or_tests(tmp_path):
    """서버 호스트 컨테이너가 빌드할 수 있게 host/ 를 묶음 안 host/ 로 함께 보낸다(.env · tests · 캐시는 뺀다)."""
    srv, host = tmp_path / "server", tmp_path / "host"
    for d in (srv, host / "agent_host", host / "tests"):
        d.mkdir(parents=True)
    (srv / "compose.yml").write_text("services: {}\n")
    (host / "Dockerfile").write_text("FROM x\n")
    (host / "agent_host" / "api.py").write_text("")
    (host / ".env").write_text("OPENAI_API_KEY=secret\n")
    (host / "tests" / "test_api.py").write_text("")
    names = _names(ops.build_bundle(srv, extra={"host": host}))
    assert {"compose.yml", "host/Dockerfile", "host/agent_host/api.py"} <= names
    assert "host/.env" not in names and not any(n.startswith("host/tests") for n in names)


def test_host_service_is_the_shared_team_host_behind_a_token():
    """서버 호스트(8766): 팀 채팅 · 작업 도구만 켜고(파일 정리 끔), 게이트웨이로 모델을 부르고, DB 는 팀 폴더 hostdata/."""
    assert ops.SERVICES["host"] == 8766
    text = (SERVER_DIR / "compose.yml").read_text(encoding="utf-8")
    host = text.split("\n  host:\n", 1)[1].split("\n\n", 1)[0]
    assert "build: ./host" in host and "env_file: []" in host and "*gpu" not in host
    assert 'user: "${OCT3_UID:-1000}' in host
    assert "../hostdata:/data" in host and "../logs:/logs" in host
    for line in ("AGENT_HOST_BIND: 0.0.0.0", "AGENT_HOST_PORT: 8000", "AGENT_HOST_DB: /data/host.db",
                 "AGENT_HOST_AGENTS: tracker", "AGENT_HOST_CLIENT: server-host",
                 "AGENT_HOST_REQUEST_LOG: /logs/host-requests.jsonl", "AGENT_HOST_SUMMARY_LOG: /logs/local-summaries.jsonl",
                 "AGENT_HOST_FLOW: ${HOST_FLOW:-1}",   # 팀원 흐름(main): 0 일 때만 끔
                 "OPENAI_REASONING_EFFORT: ${HOST_OPENAI_REASONING_EFFORT:-}",   # 유료 API(luna)로 시연할 때 none
                 "http://gateway:8000/v1"):
        assert line in host, line
    assert (REPO / "host" / "Dockerfile").exists()
    assert f"mkdir -p {ops.REMOTE_ROOT}/models {ops.REMOTE_ROOT}/logs {ops.REMOTE_ROOT}/hostdata" in ops.push_script("a", "b", "c")


def test_bundle_leaves_out_virtualenvs_and_node_modules(tmp_path):
    """10/26: host/.venv(약 280MB)가 배포 묶음에 들어갔다. 가상환경 · 내려받은 패키지는 서버로 보내지 않는다."""
    srv, host = tmp_path / "server", tmp_path / "host"
    for d in (srv, host / ".venv" / "Lib", host / "venv", host / "node_modules" / "x", host / "agent_host"):
        d.mkdir(parents=True)
    (host / ".venv" / "Lib" / "big.py").write_text("x")
    (host / "venv" / "a.py").write_text("x")
    (host / "node_modules" / "x" / "i.js").write_text("x")
    (host / "agent_host" / "api.py").write_text("")
    names = _names(ops.build_bundle(srv, extra={"host": host}))
    assert names == {"host/agent_host/api.py"}


def test_compose_host_mounts_diarize_models():
    import yaml

    host = yaml.safe_load((SERVER_DIR / "compose.yml").read_text(encoding="utf-8"))["services"]["host"]
    assert "../models/diarize:/models/diarize:ro" in host["volumes"]
    assert host["environment"]["DIARIZE_MODELS"] == "/models/diarize"
