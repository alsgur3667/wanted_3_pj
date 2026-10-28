"""서버 GPU를 지금 누가 쓰나 — 내 PC에서 10초마다 ssh로 읽어 http://localhost:8241 에 보여 준다.

    python server/gpu_now.py            (끄기: Ctrl+C. 창 없이 늘 켜 두기는 docs/server.md "지금 보기")

운영 대시보드의 GPU 기록은 cron 이 10분마다 남겨서, 지금 비어 있는지 바로 알기 어렵다(10/28).
서버에는 아무것도 바꾸지 않고 nvidia-smi · docker ps 를 읽기만 한다. 서버는 모두 wanted 계정이라 사람 이름은 모른다.
우리 컨테이너(oct3-*)인지 그 밖의 프로세스인지만 가른다(monitor.sh 처럼 다른 사람 프로세스는 pid · 메모리만).
환경 변수: OCT3_SSH_HOST(기본 wanted-server) · OCT3_GPU(우리 GPU, 기본 1). Python 3.10 이상, 추가 패키지 없음.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

POLL_SEC = 10
BUSY_MIB = 300   # 빈 GPU 도 드라이버가 80MiB 남짓 잡는다. 이 위거나 사용률 5% 이상이면 "사용 중"
BUSY_UTIL = 5
REMOTE = (
    "nvidia-smi --query-gpu=index,uuid,memory.used,memory.total,utilization.gpu --format=csv,noheader,nounits; echo ---; "
    "nvidia-smi --query-compute-apps=gpu_uuid,pid,used_memory --format=csv,noheader,nounits; echo ---; "
    "for p in $(nvidia-smi --query-compute-apps=pid --format=csv,noheader); do "
    "echo \"$p $(grep -oE '[0-9a-f]{64}' /proc/$p/cgroup 2>/dev/null | head -1)\"; done; echo ---; "
    "docker ps --no-trunc --filter name=oct3 --format '{{.ID}} {{.Names}} {{.Status}}'"
)


def parse(stdout: str) -> dict:
    """원격 명령의 네 덩어리(GPU · GPU 프로세스 · 프로세스의 컨테이너 id · 우리 컨테이너)를 읽는다."""
    parts = (stdout + "\n").split("---\n")
    gpu_rows, app_rows, cg_rows, ctr_rows = [[l for l in p.splitlines() if l.strip()] for p in (parts + [""] * 4)[:4]]
    containers, ours = {}, []
    for line in ctr_rows:
        cid, name, status = (line.split(" ", 2) + ["", ""])[:3]
        containers[cid] = name
        ours.append({"name": name, "status": status})
    owner = {}
    for line in cg_rows:
        pid, _, cid = line.partition(" ")
        owner[pid.strip()] = containers.get(cid.strip())
    apps: dict[str, list] = {}
    for line in app_rows:
        uuid, pid, mem = [x.strip() for x in line.split(",")]
        apps.setdefault(uuid, []).append({"pid": pid, "mib": int(mem), "who": owner.get(pid) or "다른 프로세스"})
    gpus = []
    for line in gpu_rows:
        idx, uuid, used, total, util = [x.strip() for x in line.split(",")]
        used, util = int(used), int(util)
        gpus.append({"i": int(idx), "used": used, "total": int(total), "util": util,
                     "busy": used >= BUSY_MIB or util >= BUSY_UTIL, "apps": apps.get(uuid, [])})
    return {"gpus": gpus, "ours": ours}


def read_once(host: str) -> dict:
    out = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", host, REMOTE],
        capture_output=True, text=True, encoding="utf-8", timeout=20,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),   # 윈도우에서 10초마다 콘솔 창이 깜빡이지 않게
    )
    if out.returncode != 0:
        raise RuntimeError(out.stderr.strip() or f"ssh 코드 {out.returncode}")
    return parse(out.stdout)


PAGE = """<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>GPU 지금</title><style>
:root{--bg:#f4f6f8;--card:#fff;--ink:#1d2b38;--sub:#5d7084;--busy:#c2412d;--free:#2f8a5b;--warn:#b7791f;--line:#dde3ea}
@media (prefers-color-scheme:dark){:root{--bg:#12171c;--card:#1b232b;--ink:#e6edf3;--sub:#93a4b5;--line:#2b3640}}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,"Malgun Gothic",sans-serif}
main{max-width:760px;margin:0 auto;padding:20px 16px}h1{font-size:20px;margin:0 0 4px}.sub{color:var(--sub);font-size:13px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px;margin-top:14px}
.card.mine{border-width:2px}.row{display:flex;justify-content:space-between;align-items:center;gap:12px}
.tag{font-weight:700;padding:3px 10px;border-radius:99px;color:#fff;font-size:14px}.busy{background:var(--busy)}.free{background:var(--free)}
.bar{height:8px;background:var(--line);border-radius:99px;margin:10px 0 6px;overflow:hidden}.bar i{display:block;height:100%;background:var(--sub)}
ul{margin:6px 0 0;padding-left:18px;color:var(--sub);font-size:14px}.warn{color:var(--warn);font-weight:700}
</style></head><body><main><h1>서버 GPU 지금</h1><div class="sub" id="at">불러오는 중…</div><div id="gpus"></div>
<div class="card"><b>우리 컨테이너</b><ul id="ours"></ul></div></main><script>
const OUR=__OUR__;
const esc=t=>String(t).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
async function tick(){let s;try{s=await (await fetch('/api')).json()}catch(e){document.getElementById('at').innerHTML='<span class="warn">이 페이지 프로그램이 꺼져 있어요</span>';return}
const age=Math.round(Date.now()/1000-s.at);const at=document.getElementById('at');
at.innerHTML=(s.at?`${age}초 전 기준 · 10초마다 갱신`:'')+(s.ok?'':` <span class="warn">읽기 실패: ${esc(s.error)}</span>`)+(s.at&&age>40?' <span class="warn">갱신이 끊겼어요</span>':'');
document.getElementById('gpus').innerHTML=s.gpus.map(g=>`<div class="card ${g.i===OUR?'mine':''}"><div class="row"><b>GPU ${g.i}${g.i===OUR?' · 우리 GPU':''}</b>
<span class="tag ${g.busy?'busy':'free'}">${g.busy?'사용 중':'비어 있음'}</span></div><div class="bar"><i style="width:${Math.round(g.used/g.total*100)}%"></i></div>
<div class="sub">메모리 ${(g.used/1024).toFixed(1)} / ${(g.total/1024).toFixed(0)}GB · 사용률 ${g.util}%</div>
${g.apps.length?'<ul>'+g.apps.map(a=>`<li>${esc(a.who)} · ${(a.mib/1024).toFixed(1)}GB (pid ${esc(a.pid)})</li>`).join('')+'</ul>':''}</div>`).join('');
document.getElementById('ours').innerHTML=s.ours.length?s.ours.map(c=>`<li>${esc(c.name)} · ${esc(c.status)}</li>`).join(''):'<li>없음</li>';}
tick();setInterval(tick,5000);
</script></body></html>"""


def serve(host: str, port: int, our_gpu: int) -> None:
    state = {"ok": False, "error": "아직 읽지 않음", "at": 0, "gpus": [], "ours": []}
    page = PAGE.replace("__OUR__", str(our_gpu)).encode()

    def poll():
        while True:
            try:
                state.update(read_once(host), ok=True, error=None, at=time.time())
            except Exception as e:   # 끊겨도 마지막 값은 두고 오류만 보인다
                state.update(ok=False, error=str(e)[:200])
            time.sleep(POLL_SEC)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith("/api"):
                body, ctype = json.dumps(state, ensure_ascii=False).encode(), "application/json; charset=utf-8"
            else:
                body, ctype = page, "text/html; charset=utf-8"
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    threading.Thread(target=poll, daemon=True).start()
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()   # 내 PC 에서만 연다


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="서버 GPU 지금 — localhost 페이지")
    ap.add_argument("--port", type=int, default=8241)
    a = ap.parse_args()
    serve(os.environ.get("OCT3_SSH_HOST", "wanted-server"), a.port, int(os.environ.get("OCT3_GPU", "1")))
