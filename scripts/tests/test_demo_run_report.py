"""scripts/demo_run_report.py — 시연 한 번의 기록(대시보드 API)을 대본 장면별 표로."""

import demo_run_report as r

STEPS = [
    {"account": "jisoo", "channel": "팀 채팅", "text": "결제 화면 좀 이상한데…", "note": "매니저는 답하지 않는다"},
    {"account": "jisoo", "channel": "요청", "text": "이거 좀 봐 주세요", "note": "되묻는다"},
    {"account": "jisoo", "channel": "회의", "text": "@매니저 회의 정리해 줘", "audio": "x.mp3", "note": "회의록"},
]
TURNS = [
    {"ts": "2026-11-02T04:32:29+00:00", "conversation": "c1", "account": "jisoo", "text": "이거 좀 봐 주세요",
     "intent": "unclear", "node": "unclear", "tools": [], "llm_calls": 2, "result": "ok", "ms": 3000},
    {"ts": "2026-11-02T04:37:38+00:00", "conversation": "c2", "account": "jisoo", "text": "@매니저 회의 정리해 줘",
     "intent": "meeting", "node": "meeting", "tools": [{"name": "tracker.draft_minutes", "approval": True, "ok": True}],
     "llm_calls": 2, "result": "ok", "ms": 25000},
    {"ts": "2026-11-02T03:00:00+00:00", "conversation": "c1", "account": "jisoo", "text": "이거 좀 봐 주세요",
     "intent": "unclear", "node": "unclear", "tools": [], "llm_calls": 2, "result": "ok", "ms": 1000},   # 창 밖
]
CALLS = [
    {"ts": "2026-11-02T04:32:30+00:00", "conversation": "c1", "path": "/v1/chat/completions", "model": "qwen",
     "prompt_tokens": 500, "completion_tokens": 30, "total_ms": 300, "status": "ok", "reply_head": "{\"intent\": \"unclear\"}"},
    {"ts": "2026-11-02T04:32:31+00:00", "conversation": "c1", "path": "/v1/chat/completions", "model": "qwen",
     "prompt_tokens": 600, "completion_tokens": 40, "total_ms": 700, "status": "ok", "reply_head": "무엇을 도와드릴까요?"},
    {"ts": "2026-11-02T04:37:20+00:00", "conversation": "c2", "path": "audio/transcriptions", "model": "whisper",
     "prompt_tokens": None, "completion_tokens": None, "total_ms": 250, "status": "ok", "audio_sec": 30.0, "reply_head": ""},
    {"ts": "2026-11-02T04:37:50+00:00", "conversation": "c2", "path": "/v1/chat/completions", "model": "qwen",
     "prompt_tokens": 4800, "completion_tokens": 1200, "total_ms": 9000, "status": "ok", "reply_head": "[도구 호출] draft"},
    {"ts": "2026-11-02T04:38:00+00:00", "conversation": "c2", "path": "/v1/chat/completions", "model": "qwen",
     "prompt_tokens": 7000, "completion_tokens": 300, "total_ms": 2600, "status": "ok", "reply_head": "회의록을 남겼어요"},
]
SINCE, UNTIL = "2026-11-02T04:30:00+00:00", "2026-11-02T04:45:00+00:00"


def test_kst_input_becomes_utc():
    assert r.to_utc("2026-11-02 13:30") == "2026-11-02T04:30:00+00:00"
    assert r.to_utc("2026-11-02T04:30:00+00:00") == "2026-11-02T04:30:00+00:00"


def test_scenes_match_turns_and_calls_in_window():
    rep = r.build(STEPS, TURNS, CALLS, SINCE, UNTIL, label="qwen", commit="abc1234")
    s1, s2, s3 = rep["scenes"]
    assert s1["turn"] is None and s1["expect_silent"] is True          # 팀 채팅: 매니저가 답하지 않는 것이 맞다
    assert (s2["intent"], s2["llm_calls"], s2["prompt_tokens"], s2["completion_tokens"]) == ("unclear", 2, 1100, 70)
    assert s2["answer"] == "무엇을 도와드릴까요?" and s2["ms"] == 3000
    assert s3["tools"] == ["tracker.draft_minutes ✓승인"] and s3["completion_tokens"] == 1500
    assert rep["totals"]["llm_calls"] == 4 and rep["totals"]["stt_chunks"] == 1 and rep["totals"]["audio_sec"] == 30.0
    assert rep["totals"]["max_completion"] == 1200 and rep["meta"]["models"] == ["qwen"]
    assert rep["meta"]["commit"] == "abc1234" and rep["meta"]["label"] == "qwen"


def test_markdown_and_html_have_every_scene():
    rep = r.build(STEPS, TURNS, CALLS, SINCE, UNTIL, label="qwen", commit="abc1234")
    md, html = r.to_markdown(rep), r.to_html(rep)
    for text in ("결제 화면 좀 이상한데…", "이거 좀 봐 주세요", "@매니저 회의 정리해 줘"):
        assert text in md and text in html
    assert "<script" not in html.lower()
    assert "&lt;b&gt;" in r.to_html({**rep, "scenes": [{**rep["scenes"][1], "answer": "<b>x</b>"}]})   # 답은 escape


def test_file_names_do_not_overwrite(tmp_path):
    rep = r.build(STEPS, TURNS, CALLS, SINCE, UNTIL, label="qwen", commit="abc1234")
    first = r.write(rep, tmp_path)
    second = r.write(rep, tmp_path)
    assert first[0] != second[0] and all(p.exists() for p in first + second)


def test_totals_do_not_count_the_next_run():
    """끝 시각 뒤에 바로 다른 실행이 이어져도, 합계는 이 실행의 장면에 묶인 호출만 센다(11/02: 서버 모델 합계에 GPT 호출이 섞였다)."""
    later = {"ts": "2026-11-02T04:45:30+00:00", "conversation": "c9", "path": "/v1/chat/completions", "model": "gpt",
             "prompt_tokens": 9999, "completion_tokens": 9999, "total_ms": 99999, "status": "error", "reply_head": "x"}
    rep = r.build(STEPS, TURNS, CALLS + [later], SINCE, UNTIL, label="qwen", commit="abc1234")
    t = rep["totals"]
    assert t["llm_calls"] == 4 and t["errors"] == 0 and t["max_completion"] == 1200 and t["max_call_ms"] == 9000
    assert t["prompt_tokens"] == 500 + 600 + 4800 + 7000 and rep["meta"]["models"] == ["qwen"]
