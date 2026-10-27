"""대시보드 데이터 읽기 시험 — 감시 기록 · 게이트웨이 호출 기록 · vLLM 지표 · 시나리오 결과."""

import json
import sqlite3

import pytest

from dashboard import sources as src

SCHEMA = """CREATE TABLE calls (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, client TEXT, account TEXT,
role TEXT, task TEXT, conversation TEXT, path TEXT, model TEXT, prompt_tokens INTEGER, completion_tokens INTEGER,
ttft_ms INTEGER, total_ms INTEGER, status TEXT, error TEXT, prompt_head TEXT, reply_head TEXT)"""


@pytest.fixture
def db(tmp_path):
    p = tmp_path / "gateway.db"
    con = sqlite3.connect(p)
    con.execute(SCHEMA)
    rows = [  # ts, account, role, task, model, prompt, completion, ttft, total, status
        ("2026-10-23T08:49:30+00:00", "jisoo", "non_dev", "classify", "m1", 300, 20, 50, 400, "ok"),
        ("2026-10-23T08:49:31+00:00", "jisoo", "non_dev", "node/intake", "m1", 1800, 120, 140, 1100, "ok"),
        ("2026-10-23T09:00:00+00:00", "hyunwoo", "dev", "node/progress", "m1", 2100, 60, 60, 500, "ok"),
        ("2026-10-24T01:00:00+00:00", "모름", "모름", "모름", "m2", 100, 10, None, 3000, "upstream_down"),
    ]
    con.executemany("INSERT INTO calls (ts, account, role, task, model, prompt_tokens, completion_tokens, ttft_ms,"
                    " total_ms, status) VALUES (?,?,?,?,?,?,?,?,?,?)", rows)
    con.commit()
    con.close()
    return p


def test_토큰_사용량_전체와_묶음별(db):
    total = src.token_usage(db, "all")
    assert total == [{"key": "전체", "calls": 4, "prompt": 4300, "completion": 210, "total": 4510}]
    by_role = {r["key"]: r["total"] for r in src.token_usage(db, "role")}
    assert by_role == {"non_dev": 2240, "dev": 2160, "모름": 110}
    by_task = {r["key"]: r["calls"] for r in src.token_usage(db, "task")}
    assert by_task["node/intake"] == 1 and by_task["classify"] == 1
    by_day = [r["key"] for r in src.token_usage(db, "day")]
    assert by_day == ["2026-10-23", "2026-10-24"]          # 한국 시각 기준 날짜


def test_토큰을_많이_쓴_요청_순위(db):
    top = src.top_calls(db, 2)
    assert [r["task"] for r in top] == ["node/progress", "node/intake"]


def test_호출_목록은_걸러_보기(db):
    rows = src.calls(db, account="jisoo")
    assert len(rows) == 2 and rows[0]["ts"] > rows[1]["ts"]      # 최근 먼저
    assert src.calls(db, status="upstream_down")[0]["model"] == "m2"


def test_응답_시간과_오류율(db):
    lat = src.latency(db)
    assert lat["count"] == 4 and lat["errors"] == 1 and lat["p50_total_ms"] in (500, 1100)
    assert lat["p95_ttft_ms"] == 140


def test_db가_없으면_빈_결과(tmp_path):
    missing = tmp_path / "none.db"
    assert src.token_usage(missing, "all") == [] and src.calls(missing) == [] and src.latency(missing)["count"] == 0


def test_감시_기록은_옛_줄과_깨진_줄이_섞여도_읽는다(tmp_path):
    f = tmp_path / "gpu-2026-10.jsonl"
    old = {"ts": "2026-10-21T19:12:02+09:00", "gpus": [{"i": 0, "used": 1, "free": 2, "total": 3, "util": 0}],
           "procs": [], "ram": {"total_mib": 10, "avail_mib": 5}, "oct3": {}}
    new = {"ts": "2026-10-26T13:50:01+09:00", "gpus": [{"i": 0, "used": 15, "free": 24069, "total": 24564, "util": 0,
           "power_w": 24.2, "temp_c": 47}], "procs": [{"uuid": "x", "pid": 1, "mib": 9}], "ram": {"total_mib": 10,
           "avail_mib": 6}, "oct3": {"oct3-llm": "running"}}
    f.write_text(json.dumps(old) + "\n{깨진 줄\n" + json.dumps(new) + "\n", encoding="utf-8")
    recs = src.read_monitor(tmp_path)
    assert len(recs) == 2 and recs[0]["gpus"][0]["power_w"] is None and recs[1]["gpus"][0]["temp_c"] == 47
    assert recs[1]["procs"] == 1 and recs[1]["oct3"] == {"oct3-llm": "running"}


def test_vLLM_지표에서_대기와_실행_요청_수():
    text = ('# HELP x\nvllm:num_requests_waiting{model_name="m"} 3.0\n'
            'vllm:num_requests_running{model_name="m"} 2.0\nvllm:gpu_cache_usage_perc{model_name="m"} 0.25\n')
    assert src.parse_metrics(text) == {"waiting": 3.0, "running": 2.0, "kv_cache": 0.25}
    assert src.parse_metrics("") == {"waiting": None, "running": None, "kv_cache": None}


RESULT = {"meta": {"label": "api-mini", "at": "2026-10-26-1500", "model": "gpt-x", "flow": "nodes"},
          "summary": {"total": 2, "passed": 1, "by_node": {}, "by_check": {}, "failed": []},
          "scores": [{"id": "A", "passed": True}, {"id": "B", "passed": False}]}


def test_시나리오_결과를_올리고_목록으로_본다(tmp_path):
    name = src.save_result(tmp_path, RESULT)
    assert name == "2026-10-26-1500-api-mini.json"
    [run] = src.list_runs(tmp_path)
    assert (run["label"], run["passed"], run["total"], run["model"]) == ("api-mini", 1, 2, "gpt-x")
    assert src.load_run(tmp_path, name)["scores"][1]["id"] == "B"


@pytest.mark.parametrize("bad", [{}, {"meta": {"label": "../x", "at": "1"}, "summary": {}, "scores": []},
                                 {"meta": {"label": "a", "at": "1"}, "summary": {}, "scores": "x"}])
def test_이상한_결과는_올리지_않는다(tmp_path, bad):
    with pytest.raises(ValueError):
        src.save_result(tmp_path, bad)


def test_결과_파일_이름은_폴더_밖을_가리킬_수_없다(tmp_path):
    with pytest.raises(ValueError):
        src.load_run(tmp_path, "../../etc/passwd")


STT = {"meta": {"at": "20261027-153000", "commit": "abc1234", "gpu_note": "", "engines": [{"name": "turbo"}]},
       "runs": [{"engine": "turbo", "model": "m", "audio": "01-coupon.m4a", "duration": 90.0, "elapsed": 3.0,
                 "rtf": 0.033, "cer": 0.08, "failed": 0, "segments": []}]}


def test_받아쓰기_비교_결과를_올리고_목록으로_본다(tmp_path):
    name = src.save_stt(tmp_path, STT)
    assert name == "stt-20261027-153000.json"
    assert src.save_stt(tmp_path, STT) != name                       # 같은 시각이어도 덮어쓰지 않는다
    rows = src.list_stt(tmp_path)
    assert rows[0]["engine"] == "turbo" and rows[0]["cer"] == 0.08 and rows[0]["file"].startswith("stt-")
    with pytest.raises(ValueError):
        src.save_stt(tmp_path, {"meta": {"at": "../x"}, "runs": []})
