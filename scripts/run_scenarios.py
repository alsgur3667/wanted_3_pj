"""시나리오 실행 · 채점 (설계: docs/superpowers/specs/2026-10-26-core-flow-design.md 6절, 계획 C4).

    python scripts/run_scenarios.py --label api-gpt-4o-mini            시나리오 전부
    python scripts/run_scenarios.py --label vl8b --only S1-pm-bug-01  하나만
    python scripts/run_scenarios.py --flow legacy --label before      예전 흐름(매니저 하나)으로 비교
    python scripts/run_scenarios.py --label vl8b --upload http://127.0.0.1:8240   결과를 대시보드에도 올린다(ops.py tunnel dashboard)

모델: OpenAI 호환 API. 주소 · 키 · 모델 이름은 환경 변수 SCENARIO_BASE_URL · SCENARIO_API_KEY · SCENARIO_MODEL
(없으면 OPENAI_BASE_URL · OPENAI_API_KEY · OPENAI_MODEL). 키는 기록에 남기지 않는다.

시나리오마다 새 시험 DB로 호스트를 프로세스 안에서 띄운다(사용자 DB · 작업 도구 토큰 · 파일 정리 기록은 쓰지 않는다).
데모 프로젝트 «쇼핑앱»의 채널에서 말한다. 승인 카드는 작업 도구(가짜 GitHub)만 승인하고, 파일 정리 등은 거절한다.
결과: docs/tests/results/<날짜-시각>-<label>.json · .md
"""
from __future__ import annotations

import argparse
import time
import shutil
import json
import os
import sys
import tempfile
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOST = ROOT / "host"
RESULTS = ROOT / "docs" / "tests" / "results"
CHECKS = ("intent", "node", "approval", "result", "must", "forbid")


# ---------- 채점(순수 함수) ----------

def score(sc: dict, run: dict) -> dict:
    """run: {reply, tool_args[], approval(bool: 승인 카드가 떴나), trace{intent, node, result, ms, llm_calls}}.
    기대 result 가 silent 면 «매니저가 아무 일도 하지 않음»(경로 기록 없음 · 답 없음)이다."""
    exp, tr = sc.get("expect") or {}, run.get("trace") or {}
    got_result = "silent" if not tr and not (run.get("reply") or "").strip() else tr.get("result")
    # 답 · 도구 인자 · 승인 카드(트래커 미리보기에 비슷한 항목이 붙는다)를 함께 본다
    text = "\n".join([run.get("reply") or "", json.dumps(run.get("tool_args") or [], ensure_ascii=False),
                      *(run.get("cards") or [])])
    failures = []
    checks = {
        "intent": tr.get("intent") == exp.get("intent"),
        "node": tr.get("node") == exp.get("node"),
        "approval": bool(run.get("approval")) == bool(exp.get("approval")),
        "result": "result" not in exp or got_result == exp["result"],
    }
    if not checks["intent"]:
        failures.append(f"intent: 기대 {exp.get('intent')} · 실제 {tr.get('intent')}")
    if not checks["node"]:
        failures.append(f"node: 기대 {exp.get('node')} · 실제 {tr.get('node')}")
    if not checks["approval"]:
        failures.append(f"approval: 기대 {exp.get('approval')} · 실제 {bool(run.get('approval'))}")
    if not checks["result"]:
        failures.append(f"result: 기대 {exp.get('result')} · 실제 {got_result}")
    def found(word: str) -> bool:   # «안드로이드|Android»: 여러 표기 중 하나
        return any(w and w in text for w in str(word).split("|"))

    missing = [m for m in sc.get("must") or [] if not found(m)]
    leaked = [f for f in sc.get("forbid") or [] if found(f)]
    checks["must"], checks["forbid"] = not missing, not leaked
    failures += [f"must: «{m}» 없음" for m in missing] + [f"forbid: «{f}» 나옴" for f in leaked]
    return {"id": sc["id"], "situation": sc.get("situation"), "expect_node": exp.get("node"), "passed": not failures,
            "checks": checks, "failures": failures, "reply": run.get("reply", ""), "tool_args": run.get("tool_args", []),
            "trace": tr, "human_check": sc.get("human_check", ""), "tags": sc.get("tags", [])}


def summarize(scores: list[dict]) -> dict:
    by_node: dict[str, dict] = {}
    for s in scores:
        b = by_node.setdefault(s["expect_node"] or "(흐름 없음)", {"total": 0, "passed": 0})   # E-1 · E-2: 기대 노드 없음
        b["total"] += 1
        b["passed"] += int(s["passed"])
    by_check = {c: sum(1 for s in scores if s["checks"].get(c)) for c in CHECKS}
    return {"total": len(scores), "passed": sum(s["passed"] for s in scores), "by_node": by_node, "by_check": by_check,
            "failed": [{"id": s["id"], "failures": s["failures"]} for s in scores if not s["passed"]]}


def aggregate(runs: list[dict]) -> dict:
    """같은 판을 여러 번 돌린 결과(json)를 묶는다: 실행 수 · 통과 수 평균 · 최소 · 최대 · 시나리오별 통과 횟수."""
    passed = [r["summary"]["passed"] for r in runs]
    by_id: dict[str, int] = {}
    for r in runs:
        for s in r["scores"]:
            by_id[s["id"]] = by_id.get(s["id"], 0) + int(s["passed"])
    return {"runs": len(runs), "total": runs[0]["summary"]["total"] if runs else 0, "passed": passed,
            "mean": sum(passed) / len(passed) if passed else 0, "min": min(passed, default=0),
            "max": max(passed, default=0), "by_id": by_id}


def aggregate_md(models: dict[str, dict], ids: list[str]) -> str:
    """모델별 묶음을 사람이 읽는 표로: 요약(평균 · 범위) + 시나리오별 통과 횟수."""
    names = list(models)
    lines = ["| 모델 | 실행 | 통과 평균 | 범위 | 실행별 |", "|---|---|---|---|---|"]
    for name, a in models.items():
        lines.append(f"| {name} | {a['runs']} | {a['mean']:.2f} / {a['total']} | {a['min']} ~ {a['max']} | "
                     f"{', '.join(map(str, a['passed']))} |")
    lines += ["", "| 시나리오 | " + " | ".join(names) + " |", "|---|" + "---|" * len(names)]
    for sid in ids:
        lines.append(f"| {sid} | " + " | ".join(f"{models[n]['by_id'].get(sid, 0)}/{models[n]['runs']}" for n in names) + " |")
    return "\n".join(lines) + "\n"


def write_results(folder: Path, label: str, scores: list[dict], meta: dict) -> dict[str, Path]:
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d-%H%M")
    summary = summarize(scores)
    base = folder / f"{stamp}-{label}"
    jpath, mpath = base.with_suffix(".json"), base.with_suffix(".md")
    jpath.write_text(json.dumps({"meta": {**meta, "label": label, "at": stamp}, "summary": summary, "scores": scores},
                                ensure_ascii=False, indent=1), encoding="utf-8")
    lines = [f"# 시나리오 결과 — {label}", "",
             f"시각 {stamp} · 모델 {meta.get('model', '?')} · 흐름 {meta.get('flow', '?')} · "
             f"통과 {summary['passed']} / {summary['total']}", "",
             "| 노드 | 통과 / 전체 |", "|---|---|"]
    lines += [f"| {n} | {b['passed']} / {b['total']} |" for n, b in sorted(summary["by_node"].items())]
    lines += ["", "| 시나리오 | 결과 | 경로(의도 → 노드) | 틀린 곳 | 사람이 볼 것 |", "|---|---|---|---|---|"]
    for s in scores:
        tr = s["trace"]
        lines.append(f"| {s['id']} | {'통과' if s['passed'] else '실패'} | {tr.get('intent')} → {tr.get('node')} | "
                     f"{'; '.join(s['failures']).replace('|', '/') or '—'} | {s['human_check'].replace('|', '/')} |")
    lines += ["", "## 답 (사람 확인용)", ""]
    for s in scores:
        lines += [f"### {s['id']}", "", "> " + (s["reply"] or "(글 없음)").replace("\n", "\n> "), ""]
        if s["tool_args"]:
            lines += ["도구 인자: `" + json.dumps(s["tool_args"], ensure_ascii=False)[:600].replace("`", "'") + "`", ""]
    mpath.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"json": jpath, "md": mpath}


def upload(path: Path, dashboard: str, opener=urllib.request.urlopen) -> str:
    """결과 json 을 대시보드(POST /api/runs)에 올리고, 서버에 저장된 파일 이름을 돌려준다."""
    req = urllib.request.Request(dashboard.rstrip("/") + "/api/runs", data=Path(path).read_bytes(), method="POST",
                                 headers={"Content-Type": "application/json"})
    with opener(req, timeout=10) as r:
        return json.loads(r.read().decode("utf-8"))["file"]


# ---------- 실행(호스트를 프로세스 안에서) ----------

class _NoTeam:
    """팀 파일이 없는 저장소처럼 군다(GitHub 에 연결된 시나리오에서 호스트가 팀 파일을 찾는다)."""

    def fetch(self, repo, path):
        from agent_host.team import TeamError
        raise TeamError(f"시나리오 실행: 팀 파일 없음({repo}/{path})")


class _ScriptedOCR:
    """시나리오의 images[].text 를 차례로 돌려준다(실제 OCR 대신, 결과가 매번 같게)."""

    def __init__(self, texts: list[str]):
        self.texts = list(texts)

    def read(self, image: bytes) -> str:
        return self.texts.pop(0) if self.texts else ""


DEMO_REPO = "demo/shopping-app"


def demo_tracker() -> tuple[list[dict], list[dict]]:
    """시연 저장소(docs/demo/README.md)와 같은 이슈 #1~#8 · PR #9(병합) · #10(리뷰 대기). 원본은 seed_demo_repo.DEMO."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from seed_demo_repo import DEMO

    issues = [{"number": n, "title": i["title"], "body": i["body"], "state": i.get("state", "open"),
               "labels": list(i.get("labels") or [])} for n, i in enumerate(DEMO["issues"], start=1)]
    numbers = {i["title"]: i["number"] for i in issues}
    pulls = []
    for n, pr in enumerate(DEMO["pulls"], start=len(issues) + 1):
        body = pr["body"]
        for title, num in numbers.items():
            body = body.replace(f"{{이슈:{title}}}", f"#{num}")
        pulls.append({"number": n, "title": pr["title"], "body": body, "state": "closed" if pr.get("merge") else "open",
                      "merged": bool(pr.get("merge"))})
    return issues, pulls


def fake_github(issues: list[dict], pulls: list[dict] = ()):
    """깔아 둔 이슈 · PR 로 답하는 가짜 GitHub API(trackers.Http 모양). 새 이슈는 다음 번호."""
    web = f"https://github.com/{DEMO_REPO}"
    rows = {i["number"]: {"title": i["title"], "body": i.get("body", ""), "state": i.get("state", "open"), "pr": False,
                          "labels": list(i.get("labels") or [])} for i in issues}
    rows.update({p["number"]: {"title": p["title"], "body": p.get("body", ""), "state": p.get("state", "open"), "pr": True,
                               "merged": bool(p.get("merged"))} for p in pulls})

    def view(n: int) -> dict:
        r = rows[n]
        item = {"number": n, "title": r["title"], "body": r["body"], "state": r["state"],
                "html_url": f"{web}/{'pull' if r['pr'] else 'issues'}/{n}",
                "labels": [{"name": name} for name in r.get("labels") or []]}
        if r["pr"]:   # 병합된 PR 은 merged_at 이 있어야 «PR 병합»으로 보인다(trackers._github_state)
            item["pull_request"] = {"url": f"{web}/pull/{n}",
                                    "merged_at": "2026-10-20T09:00:00Z" if r.get("merged") else None}
        return item

    def http(method, url, headers, body=None, timeout=15):
        path, _, query = url.partition("?")
        q = dict(p.split("=", 1) for p in query.split("&") if "=" in p)
        if method == "GET" and path.endswith("/pulls"):   # 열린 PR(병합 · 닫힌 것 빼고)
            found = [n for n, r in sorted(rows.items(), reverse=True) if r["pr"] and r["state"] == "open"]
            return 200, [{**view(n), "draft": False} for n in found[:int(q.get("per_page", 30))]]
        if method == "GET" and path.endswith("/issues"):
            state = q.get("state", "open")
            found = [n for n, r in sorted(rows.items(), reverse=True)
                     if state == "all" or (r["state"] == "open" and not r["pr"])]
            return 200, [view(n) for n in found[:int(q.get("per_page", 30))]]
        if method == "POST" and path.endswith("/issues"):
            n = max(rows, default=0) + 1
            rows[n] = {"title": body["title"], "body": body.get("body", ""), "state": "open", "pr": False}
            return 201, view(n)
        if method == "POST" and path.endswith("/comments"):
            return 201, {"html_url": f"{web}/issues/{path.rsplit('/', 2)[-2]}#issuecomment-1"}
        return 404, {"message": "Not Found"}

    return http


def run_one(sc: dict, llm, flow: str) -> dict:
    sys.path.insert(0, str(HOST))
    from fastapi.testclient import TestClient

    from agent_host.api import create_app
    from agent_host.store import Store

    keys = ("AGENT_HOST_TRACE", "FILEFLOW_JOURNAL", "FILEFLOW_CONTENT_DB")
    saved = {k: os.environ.get(k) for k in keys}
    try:
        return _run_one(sc, llm, flow, sc["account"], create_app, Store, TestClient)
    finally:   # 같은 프로세스의 다른 일에 설정이 남지 않게
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


CHECK_NEEDED = "(확인 필요"


def _silent_wav(seconds: float) -> bytes:
    import io
    import wave

    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * int(16000 * seconds))
    return buf.getvalue()


def _scripted_stt(transcript: list[str]):
    """시나리오의 audio.transcript 를 30초 조각마다 차례로 돌려주는 STT(실제 Whisper 대신, 결과가 매번 같게).
    «(확인 필요»로 시작하는 조각은 500 으로 답해 받아쓰기 실패를 흉내 낸다."""
    import httpx

    from agent_host.transcribe import SttClient

    left = list(transcript)

    def handler(request):
        text = left.pop(0) if left else ""
        if text.startswith(CHECK_NEEDED):
            return httpx.Response(500, json={"error": "scenario"})
        return httpx.Response(200, json={"text": text})

    return SttClient("http://scenario-stt/v1", "scenario-stt", http=httpx.Client(transport=httpx.MockTransport(handler)))


def _tracker(sc: dict) -> dict:
    seed = sc.get("tracker")
    if not seed:
        return {"tracker_env": {}}
    issues, pulls = demo_tracker() if seed == "demo" else (seed.get("issues", []), seed.get("pulls", []))
    return {"tracker_env": {"GITHUB_TOKEN": "scenario-fake"}, "tracker_http": fake_github(issues, pulls)}


def _run_one(sc, llm, flow, acc, create_app, Store, TestClient) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        db = Path(tmp) / "host.db"
        os.environ["AGENT_HOST_TRACE"] = str(Path(tmp) / "trace.jsonl")
        # 파일 정리 기록 · 내용 색인도 시험 폴더에(내 PC 의 FileFlow 기록을 읽거나 쓰지 않게)
        os.environ["FILEFLOW_JOURNAL"] = str(Path(tmp) / "journal.jsonl")
        os.environ["FILEFLOW_CONTENT_DB"] = str(Path(tmp) / "content.db")
        images = sc.get("images") or []
        ocr = _ScriptedOCR([i["text"] for i in images])
        audio = sc.get("audio")
        stt = {"stt": _scripted_stt(audio["transcript"])} if audio else {}
        app = create_app(HOST, llm, db, team_source=_NoTeam(), flow=flow != "legacy", ocr=lambda: ocr,
                         require_token=False, **_tracker(sc), **stt)   # 셸에 AGENT_HOST_BIND 가 남아 있어도 토큰을 요구하지 않는다
        store = Store(db)   # 데모 계정 · 프로젝트는 create_app 이 먼저 만든다
        store.add_account(acc["id"], acc.get("name", acc["id"]), acc["role"], acc.get("title", ""))
        project = store.find_project("쇼핑앱")
        members = list(dict.fromkeys([m["id"] for m in project["members"]] + [acc["id"]]))
        store.update_project(project["id"], name=project["name"], guide=project.get("guide", ""), members=members)
        if sc.get("tracker"):
            # 팀 전원이 시연 저장소를 쓴다. 비개발자의 할 일은 개발자 도구로 가므로(10/29) 말한 사람만 바꾸면 다른 곳으로 간다
            for member in members:
                store.set_connection(project["id"], member, "github", DEMO_REPO)
        project = store.get_project(project["id"])
        from scenarios import channel_of   # 채널은 시나리오 문서 표와 같은 규칙으로
        place = channel_of(sc)
        h = {"X-Agent-Host": "1", "X-Agency-Account": acc["id"]}
        reply, args, results, cards, approval = "", [], [], [], False
        calls = []                             # [{name: «직원.도구», args}] — 회의록 채점(eval_meeting.py)이 쓴다
        names: dict[str, str] = {}             # 도구 호출 id → «직원.도구»
        approved, denied = [], []
        with TestClient(app, base_url="http://127.0.0.1:8765") as client:
            if place == "팀 채팅":
                conv_id = project["team_chat_id"]
            elif place == "내 대화":
                conv_id = client.post("/conversations", headers=h, json={"preset_id": acc["role"]}).json()["id"]
            else:
                conv_id = next(c for c in project["channels"] if c["name"] == place)["id"]
            paths = [str(ROOT / i["file"]) for i in images]
            audio_ids = []
            if audio:   # 조각 수 = transcript 줄 수가 되게 30초 × 줄 수보다 조금 짧은 무음 녹음을 올린다
                import base64

                wav = _silent_wav(30 * len(audio["transcript"]) - 5)
                up = client.post("/uploads", headers=h, json={"name": audio["name"].rsplit(".", 1)[0] + ".wav",
                                                              "data": base64.b64encode(wav).decode()})
                audio_ids = [up.json()["id"]]
            for n, text in enumerate(sc["turns"]):
                reply = ""
                body = {"text": text, "preset_id": acc["role"], "images": paths if n == 0 else [],
                        "audio_ids": audio_ids if n == 0 else []}
                with client.stream("POST", f"/conversations/{conv_id}/messages", headers=h, json=body) as r:
                    if r.status_code != 200:   # 오류를 «조용함»(silent)으로 채점하지 않게 바로 멈춘다
                        r.read()
                        raise RuntimeError(f"{sc['id']}: 호스트가 HTTP {r.status_code}로 답함 — {r.text[:200]}")
                    for line in r.iter_lines():
                        if not line.startswith("data: "):
                            continue
                        e = json.loads(line[6:])
                        if e["type"] == "text_delta":
                            reply += e["text"]
                        elif e["type"] == "tool_call":
                            args.append(e.get("args"))
                            names[e.get("call_id")] = f"{e.get('agent')}.{e.get('tool')}"
                            calls.append({"name": names[e.get("call_id")], "args": e.get("args") or {}})
                        elif e["type"] == "tool_result":
                            results.append({k: e.get(k) for k in ("ok", "summary", "error", "table")})   # 표: 답의 사실 확인(eval_roles.py)
                        elif e["type"] == "approval_request":
                            # 작업 도구 카드만 승인한다(가짜 GitHub 에만 쓴다). 파일 정리 등은 실제 PC 를 바꿀 수 있어 거절
                            approval = True
                            cards.append(e.get("summary", "") + "\n" + json.dumps(e.get("table"), ensure_ascii=False))
                            name = names.get(e.get("call_id"), "")
                            ok = name.startswith("tracker.")
                            (approved if ok else denied).append(name)
                            client.post(f"/approvals/{e['approval_id']}", headers=h, json={"approve": ok})
                        elif e["type"] == "error":
                            reply += f"\n[오류] {e.get('message')}"
        trace_path = Path(os.environ["AGENT_HOST_TRACE"])
        lines = trace_path.read_text(encoding="utf-8").splitlines() if trace_path.exists() else []
        trace = json.loads(lines[-1]) if lines else {}
    return {"reply": reply.strip(), "tool_args": args, "tool_results": results, "cards": cards, "approval": approval,
            "approved": approved, "denied": denied, "trace": trace, "tool_calls": calls}


def _write_aggregate(label: str, prefixes: list[str]) -> int:
    models, ids = {}, []
    for prefix in prefixes:
        runs = [json.loads(f.read_text(encoding="utf-8")) for f in sorted(RESULTS.glob("*.json"))
                if json.loads(f.read_text(encoding="utf-8"))["meta"].get("label", "").startswith(prefix)]
        if not runs:
            print(f"«{prefix}»로 시작하는 결과가 없다")
            return 2
        models[prefix] = aggregate(runs)
        ids += [s["id"] for s in runs[0]["scores"] if s["id"] not in ids]
    out = RESULTS / f"{datetime.now().strftime('%Y-%m-%d-%H%M')}-{label}.md"
    out.write_text(f"# 여러 번 실행 묶음 — {label}\n\n" + aggregate_md(models, ids), encoding="utf-8")
    print(out)
    return 0


class _ModelOff:
    """model: off 시나리오(E-1): 모델 서버가 꺼진 것처럼 연결 오류를 낸다."""

    async def stream(self, messages, tools, meta=None):
        from agent_host.llm import LLMError
        raise LLMError("모델 서버(127.0.0.1:8210)에 연결할 수 없다 — 시나리오에서 끈 상태", retryable=True)
        yield  # pragma: no cover


class ProgressLog:
    """측정 진행을 항목마다 한 줄씩 남긴다(결과 파일 옆 .progress.jsonl). 도중에 봐도 진행률 · 남은 시간을 안다."""

    def __init__(self, folder: Path, name: str, total: int, at: str | None = None, clock=time.monotonic):
        at = at or datetime.now().strftime("%Y-%m-%d-%H%M")
        self.path = Path(folder) / f"{at}-{name}.progress.jsonl"
        self.total, self.done, self.passed, self._clock = total, 0, 0, clock
        self._start = clock()

    def add(self, item: str, passed: bool, note: str = "") -> None:
        self.done += 1
        self.passed += bool(passed)
        elapsed = round(self._clock() - self._start, 1)
        row = {"at": datetime.now().isoformat(timespec="seconds"), "done": self.done, "total": self.total, "item": item,
               "passed": bool(passed), "passed_so_far": self.passed, "elapsed_sec": elapsed,
               "eta_sec": round(elapsed / self.done * (self.total - self.done), 1), "note": note}
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def llm_factory(environ, which=shutil.which):
    """(모델 만들기, 결과에 남길 조건). 쓸 모델이 없으면 None. SCENARIO_LLM=cli 면 키 없이 내 PC CLI, 아니면 SCENARIO_* · OPENAI_*."""
    if str(HOST) not in sys.path:
        sys.path.insert(0, str(HOST))
    if (environ.get("SCENARIO_LLM") or "") == "cli":
        from agent_host.cli_llm import cli_from_env

        cli = cli_from_env({**environ, "LLM_CLI": ""}, which)
        if cli is None:
            return None
        return (lambda: cli), {"model": cli.model, "base_url": cli.where, "reasoning_effort": None}
    from agent_host.llm import OpenAILLM

    base = environ.get("SCENARIO_BASE_URL") or environ.get("OPENAI_BASE_URL") or None
    key = environ.get("SCENARIO_API_KEY") or environ.get("OPENAI_API_KEY")
    model = environ.get("SCENARIO_MODEL") or environ.get("OPENAI_MODEL")
    # 추론 모델(예: gpt-5.6-luna)은 chat completions 에서 도구를 쓰려면 none 이어야 한다
    effort = environ.get("SCENARIO_REASONING_EFFORT") or environ.get("OPENAI_REASONING_EFFORT") or None
    if not key or not model:
        return None
    return (lambda: OpenAILLM(key, model, base, effort)), {"model": model, "base_url": base or "openai",
                                                            "reasoning_effort": effort}


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--only", default="")
    ap.add_argument("--flow", default="nodes", choices=["nodes", "legacy"])
    ap.add_argument("--upload", default="", help="대시보드 주소(예: http://127.0.0.1:8240). 주면 결과를 올린다")
    ap.add_argument("--aggregate", nargs="*", default=None, metavar="라벨앞부분",
                    help="모델을 부르지 않고, 결과 폴더에서 라벨이 이 앞부분으로 시작하는 실행들을 묶어 표를 만든다")
    a = ap.parse_args(argv)
    if a.aggregate is not None:
        return _write_aggregate(a.label, a.aggregate)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    sys.path.insert(0, str(HOST))
    import scenarios
    picked = llm_factory(os.environ)
    if picked is None:
        print("SCENARIO_API_KEY · SCENARIO_MODEL(또는 OPENAI_*)를 넣거나 SCENARIO_LLM=cli 로 고르고 Claude CLI 를 설치해 주세요")
        return 2
    make_llm, meta = picked
    items, problems = scenarios.load()
    if problems:
        print("시나리오 형식 문제:", *problems, sep="\n  ")
        return 2
    only = {x for x in a.only.split(",") if x}
    items = [sc for sc in items if not only or sc["id"] in only]
    progress = ProgressLog(RESULTS, a.label, len(items))
    scores = []
    for sc in items:
        llm = _ModelOff() if scenarios.model_off(sc) else make_llm()
        result = score(sc, run_one(sc, llm, a.flow))
        scores.append(result)
        progress.add(sc["id"], result["passed"], "; ".join(result["failures"]))
        print(f"{'통과' if result['passed'] else '실패'} {sc['id']} {'; '.join(result['failures'])}", flush=True)
    paths = write_results(RESULTS, a.label, scores, {**meta, "flow": a.flow})
    s = summarize(scores)
    print(f"통과 {s['passed']} / {s['total']} · {paths['md']}")
    if a.upload:
        try:
            print("대시보드에 올림:", upload(paths["json"], a.upload))
        except OSError as e:                     # 터널이 안 열려 있어도 결과 파일은 이미 남았다
            print(f"대시보드에 올리지 못함({e}). 결과 파일은 남아 있다: {paths['json']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
