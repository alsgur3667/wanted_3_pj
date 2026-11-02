"""호스트 기록 파일(jsonl) 보관 기간(#187) — 30일이 지난 줄은 켤 때와 정해진 줄 수를 쓸 때마다 지운다."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from agent_host.jsonl_keep import JsonlFile


def _ago(days: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")


def _lines(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]


def test_old_lines_are_removed_on_open(tmp_path):
    p = tmp_path / "trace.jsonl"
    p.write_text("".join(json.dumps({"ts": _ago(d), "n": d}) + "\n" for d in (40, 31, 29, 1)), encoding="utf-8")
    JsonlFile(p, keep_days=30)
    assert [r["n"] for r in _lines(p)] == [29, 1]


def test_append_adds_one_line(tmp_path):
    p = tmp_path / "sub" / "requests.jsonl"
    f = JsonlFile(p)
    f.append({"ts": _ago(0), "path": "/conversations", "who": "지수"})
    [row] = _lines(p)
    assert row["path"] == "/conversations" and row["who"] == "지수"


def test_prunes_again_every_n_writes(tmp_path):
    p = tmp_path / "trace.jsonl"
    f = JsonlFile(p, keep_days=30, every=3)
    p.write_text(json.dumps({"ts": _ago(60)}) + "\n", encoding="utf-8")   # 켠 뒤에 생긴 오래된 줄(시계가 지남)
    f.append({"ts": _ago(0)})
    f.append({"ts": _ago(0)})
    assert len(_lines(p)) == 3
    f.append({"ts": _ago(0)})                                              # 세 번째 쓰기에서 정리
    assert len(_lines(p)) == 3 and all(r["ts"] > _ago(1) for r in _lines(p))


def test_other_time_key_and_lines_without_time_are_kept(tmp_path):
    p = tmp_path / "local-summaries.jsonl"
    p.write_text(json.dumps({"received": _ago(45)}) + "\n" + json.dumps({"received": _ago(2)}) + "\n"
                 + "{깨진 줄\n" + json.dumps({"other": 1}) + "\n", encoding="utf-8")
    JsonlFile(p, time_key="received")
    text = p.read_text(encoding="utf-8").splitlines()
    assert len(text) == 3 and "{깨진 줄" in text            # 시각을 모르는 줄은 지우지 않는다


def test_missing_file_is_fine(tmp_path):
    JsonlFile(tmp_path / "none.jsonl")
    assert not (tmp_path / "none.jsonl").exists()


def test_naive_timestamp_is_read_as_utc(tmp_path):
    p = tmp_path / "trace.jsonl"
    old = (datetime.now(timezone.utc) - timedelta(days=40)).replace(tzinfo=None).isoformat()
    p.write_text(json.dumps({"ts": old}) + "\n", encoding="utf-8")
    JsonlFile(p)
    assert p.read_text(encoding="utf-8") == ""


def test_trace_log_prunes_old_lines(tmp_path):
    from agent_host.trace import TraceLog

    p = tmp_path / "trace.jsonl"
    p.write_text(json.dumps({"ts": _ago(40)}) + "\n", encoding="utf-8")
    t = TraceLog(p)
    t.write({"ts": _ago(0), "conversation": "c-1"})
    assert [r.get("conversation") for r in _lines(p)] == ["c-1"]


def test_server_host_request_log_prunes_old_lines(tmp_path, monkeypatch):
    from tests.test_session import client

    log_file = tmp_path / "requests.jsonl"
    log_file.write_text(json.dumps({"ts": _ago(40), "path": "/old"}) + "\n", encoding="utf-8")
    monkeypatch.setenv("AGENT_HOST_REQUEST_LOG", str(log_file))
    c = client(tmp_path, monkeypatch, require_token=True)
    c.get("/health")
    assert "/old" not in log_file.read_text(encoding="utf-8")


def test_same_path_shares_one_lock(tmp_path):
    """같은 파일을 두 곳에서 열어도 정리 중에 붙인 줄을 잃지 않게 잠금을 함께 쓴다(리뷰 #190)."""
    assert JsonlFile(tmp_path / "a.jsonl")._lock is JsonlFile(tmp_path / "a.jsonl")._lock
