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
    assert "docker compose -p oct3 --profile llm up -d llm" in cmd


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
    args = ops.tunnel_args("llm", host="wanted-server")
    assert args == ["ssh", "-N", "-L", "8210:127.0.0.1:8210", "wanted-server"]
    with pytest.raises(ops.OpsError):
        ops.tunnel_args("grafana", host="wanted-server")
