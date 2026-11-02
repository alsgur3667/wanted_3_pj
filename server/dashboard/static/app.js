// 운영 대시보드 화면. 데이터는 /api/* 에서 받고, 글은 모두 escape 한다(호출 기록에 사용자 글이 들어 있다).
const $ = (s, el = document) => el.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const num = (v) => (v == null ? "—" : Number(v).toLocaleString("ko-KR"));
const ms = (v) => (v == null ? "—" : v >= 1000 ? `${(v / 1000).toFixed(1)}초` : `${v}ms`);
const api = async (p, opt) => { const r = await fetch(p, opt); if (!r.ok) throw new Error(`${p} ${r.status}`); return r.json(); };
const kst = (ts) => { if (!ts) return "—"; const d = new Date(ts); return d.toLocaleString("ko-KR", { timeZone: "Asia/Seoul", month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" }); };
// 노드 이름(호스트 flow.py). 옛 실행 결과(intake · minutes …)도 읽히게 옛 이름도 둔다
const NODE = { request: "요청 정리", status: "진행 답변", change: "통역", report: "진행 보고", files: "파일 정리", meeting: "회의 정리",
  out_of_scope: "범위 안내", chat: "대화", unclear: "되묻기", "(흐름 없음)": "흐름 없음(꺼짐 · 팀 채팅)",
  intake: "접수", minutes: "회의 서기", progress: "진행 알림", interpret: "통역", ask: "되묻기" };
const ROLE = { dev: "개발자", non_dev: "비개발자", "모름": "모름" };
const TITLES = { overview: "개요", scenarios: "시나리오", stt: "받아쓰기", calls: "호출과 토큰", turns: "대화", system: "시스템", training: "학습 기록" };
const KIND = { llm: "LLM", stt: "STT", embed: "임베딩" };
const RESULT = { ok: "성공", asked: "되물음", denied: "승인 거절", failed: "도구 실패", cut: "끊김", error: "오류" };
const sec = (v) => (v == null ? "—" : v >= 60 ? `${Math.floor(v / 60)}분 ${Math.round(v % 60)}초` : `${v}초`);
// 호출 한 줄의 «양»: LLM · 임베딩은 토큰, STT 는 받아쓴 오디오 길이
const amount = (r) => (r.kind === "stt" ? `오디오 ${sec(r.audio_sec)}` : r.kind === "embed" ? `입력 ${num(r.prompt_tokens)}`
  : `입력 ${num(r.prompt_tokens)} · 출력 ${num(r.completion_tokens)}`);
const charts = {};
const css = (name) => getComputedStyle(document.documentElement).getPropertyValue(name).trim();

function chart(id, config) {
  if (!window.Chart) return;
  charts[id]?.destroy();
  Chart.defaults.font.family = "Pretendard, system-ui, sans-serif";
  Chart.defaults.color = css("--muted");
  Chart.defaults.borderColor = css("--line");
  charts[id] = new Chart($(`#${id}`), config);
}

function bars(rows) {
  return rows.map(([label, ok, total]) => {
    const pct = total ? Math.round((ok / total) * 100) : 0;
    return `<div class="bar"><span>${esc(label)}</span><div class="track" role="img" aria-label="${esc(label)} ${ok}/${total}"><div class="fill" style="width:${pct}%"></div></div><span class="n">${ok}/${total}</span></div>`;
  }).join("");
}

function table(head, rows, opts = {}) {
  if (!rows.length) return `<p class="hint">${esc(opts.empty || "아직 기록이 없다.")}</p>`;
  const th = head.map((h) => `<th class="${h.r ? "r" : ""}">${esc(h.t)}</th>`).join("");
  const tr = rows.map((r, i) => `<tr class="${opts.onRow ? "click" : ""}" data-i="${i}">${head.map((h) => `<td class="${h.r ? "r" : ""}">${h.f(r)}</td>`).join("")}</tr>`).join("");
  return `<div class="tablewrap"><table><thead><tr>${th}</tr></thead><tbody>${tr}</tbody></table></div>`;
}

function open(html) { $("#detail-body").innerHTML = html; $("#detail").showModal(); }

// ---------- 개요 ----------
async function modelCard() {
  $("#ov-model").innerHTML = `<h2>모델</h2><p class="hint">확인하는 중…</p>`;
  const m = await api("/api/models").catch((e) => ({ models: [], error: e.message }));
  const on = m.models.length > 0;
  $("#ov-model").innerHTML = `<h2>모델</h2>
    <p><span class="pill ${on ? "on" : "off"}">${on ? "응답함" : "꺼짐"}</span></p>
    ${on ? `<dl class="kv"><dt>모델</dt><dd>${esc(m.models[0].id)}</dd><dt>문맥</dt><dd>${num(m.models[0].max_model_len)}토큰</dd>
      <dt>처리 중</dt><dd>${num(m.queue.running)}건</dd><dt>대기</dt><dd>${num(m.queue.waiting)}건</dd>
      <dt>KV 캐시</dt><dd>${m.queue.kv_cache == null ? "—" : Math.round(m.queue.kv_cache * 100) + "%"}</dd></dl>`
      : `<p class="hint">${esc(m.error || "모델 서버가 꺼져 있다")}</p>`}`;
}

async function overview() {
  modelCard();          // 기다리지 않는다(꺼져 있으면 늦게 답한다)
  const d = await api("/api/overview");
  const t = d.tokens_today, all = d.tokens, lat = d.latency;
  const stats = [
    ["오늘 LLM 호출", num(t.calls), `누적 ${num(all.calls)}건`],
    ["오늘 LLM 토큰", num(t.total), `입력 ${num(t.prompt)} · 출력 ${num(t.completion)}`],
    ["첫 응답(중앙값)", ms(lat.p50_ttft_ms), `느린 5% ${ms(lat.p95_ttft_ms)}`],
    ["오류", num(lat.errors), `${num(lat.count)}건 중 · 출력 ${lat.tokens_per_s ?? "—"}토큰/초`],
  ];
  $("#ov-stats").innerHTML = stats.map(([k, v, s]) => `<article class="card stat"><h2>${esc(k)}</h2><div class="num">${esc(v)}</div><div class="sub">${esc(s)}</div></article>`).join("");
  $("#ov-gpu").innerHTML = `<h2>GPU <span class="hint">· ${esc(kst(d.monitor_ts))} 기록</span></h2>` + (d.gpu.length ? d.gpu.map((g) => {
    const used = g.total ? Math.round((g.used / g.total) * 100) : 0;
    return `<div style="margin-bottom:12px"><div class="path"><strong>GPU ${esc(g.i)}</strong><span class="hint" style="margin:0">${num(g.used)} / ${num(g.total)} MiB · 사용률 ${num(g.util)}% · ${g.power_w == null ? "전력 —" : g.power_w + "W"} · ${g.temp_c == null ? "온도 —" : g.temp_c + "°C"}</span></div><div class="meter" role="img" aria-label="메모리 ${used}%"><i style="width:${used}%"></i></div></div>`;
  }).join("") : `<p class="hint">감시 기록이 없다.</p>`);
  $("#ov-runs").innerHTML = table([{ t: "실행", f: (r) => esc(r.label) }, { t: "모델", f: (r) => esc(r.model) }, { t: "통과", r: 1, f: (r) => `${num(r.passed)}/${num(r.total)}` }], d.runs, { empty: "아직 올린 결과가 없다. scripts/run_scenarios.py --upload" });
  const latest = d.runs[0];
  if (!latest) { $("#ov-scen").innerHTML = `<h2>시나리오 통과</h2><p class="hint">아직 실행 결과가 없다.</p>`; return; }
  const run = await api(`/api/runs/${encodeURIComponent(latest.file)}`);
  const nodes = Object.entries(run.summary.by_node || {}).map(([n, b]) => [NODE[n] || n, b.passed, b.total]);
  $("#ov-scen").innerHTML = `<h2>시나리오 통과 · ${esc(latest.label)}</h2>
    <div class="big"><b>${num(latest.passed)}</b><span>/ ${num(latest.total)} · ${esc(latest.model)} · 흐름 ${esc(latest.flow)}</span></div>${bars(nodes)}`;
}

// ---------- 시나리오 ----------
// 같은 판을 여러 번 돌린 묶음: 라벨 끝의 -r1 · -r2 를 떼고 모은다
const batch = (label) => String(label || "").replace(/-r\d+$/, "");

function compare(runs) {
  const ordered = [...runs].sort((a, b) => String(a.at).localeCompare(String(b.at)));
  const models = [...new Set(ordered.map((r) => r.model))];
  const palette = [css("--accent"), css("--warn"), css("--pass"), css("--fail")];
  chart("ch-runs", { type: "line", data: { labels: ordered.map((r) => `${String(r.at).slice(11)} ${r.label}`),
    datasets: models.map((m, i) => ({ label: m, data: ordered.map((r) => (r.model === m ? r.passed : null)), spanGaps: true,
      borderColor: palette[i % palette.length], backgroundColor: palette[i % palette.length], tension: 0.2 })) },
    options: { maintainAspectRatio: false, scales: { x: { ticks: { display: false } }, y: { min: 0, suggestedMax: ordered[0]?.total || 30, title: { display: true, text: "통과 수" } } } } });
  const groups = [];
  for (const r of ordered) {
    let g = groups.find((x) => x.key === batch(r.label) && x.model === r.model);
    if (!g) groups.push((g = { key: batch(r.label), model: r.model, total: r.total, passed: [], at: r.at }));
    g.passed.push(r.passed);
  }
  $("#sc-compare").innerHTML = table([
    { t: "묶음", f: (g) => esc(g.key) }, { t: "모델", f: (g) => esc(g.model) }, { t: "실행", r: 1, f: (g) => g.passed.length },
    { t: "통과 평균", r: 1, f: (g) => `${(g.passed.reduce((a, b) => a + b, 0) / g.passed.length).toFixed(2)} / ${num(g.total)}` },
    { t: "범위", r: 1, f: (g) => `${Math.min(...g.passed)} ~ ${Math.max(...g.passed)}` }], groups.reverse());
}

async function scenarios() {
  const runs = await api("/api/runs");
  if (runs.length) compare(runs);
  const sel = $("#run-select");
  if (!runs.length) { $("#sc-list").innerHTML = `<p class="hint">아직 올린 결과가 없다.</p>`; sel.innerHTML = ""; return; }
  if (!sel.options.length) sel.innerHTML = runs.map((r) => `<option value="${esc(r.file)}">${esc(r.at)} · ${esc(r.label)} (${num(r.passed)}/${num(r.total)})</option>`).join("");
  const run = await api(`/api/runs/${encodeURIComponent(sel.value || runs[0].file)}`);
  const m = run.meta || {};
  $("#run-meta").textContent = `모델 ${m.model ?? "?"} · 흐름 ${m.flow ?? "?"} · 통과 ${run.summary.passed}/${run.summary.total}`;
  $("#sc-nodes").innerHTML = `<h2>노드별 통과</h2>` + bars(Object.entries(run.summary.by_node || {}).map(([n, b]) => [NODE[n] || n, b.passed, b.total]));
  const labels = { intent: "의도", node: "노드", approval: "승인 카드", result: "결과", must: "반드시", forbid: "금지" };
  $("#sc-checks").innerHTML = `<h2>검사별 통과</h2>` + bars(Object.entries(run.summary.by_check || {}).map(([c, n]) => [labels[c] || c, n, run.summary.total]));
  $("#sc-list").innerHTML = run.scores.map((s, i) => {
    const tr = s.trace || {}, c = s.checks || {};
    const exp = `<span class="arrow">기대</span>`;
    return `<div class="scen" data-i="${i}" tabindex="0" role="button">
      <div class="head"><span class="id">${esc(s.id)}</span><span class="badge ${s.passed ? "ok" : "bad"}">${s.passed ? "통과" : "실패"}</span></div>
      <div class="path" style="margin-top:8px">${exp}<span class="chip plain">${esc(NODE[s.expect_node] || s.expect_node)}</span>
        <span class="arrow">실제</span><span class="chip ${c.intent ? "ok" : "bad"}">${esc(tr.intent ?? "—")}</span><span class="arrow">→</span>
        <span class="chip ${c.node ? "ok" : "bad"}">${esc(NODE[tr.node] || tr.node || "—")}</span>
        <span class="chip ${c.approval ? "ok" : "bad"}">승인 카드 ${c.approval ? "맞음" : "틀림"}</span></div>
      ${s.failures?.length ? `<div class="why">${s.failures.map(esc).join(" · ")}</div>` : ""}</div>`;
  }).join("");
  document.querySelectorAll(".scen").forEach((el) => {
    const show = () => { const s = run.scores[+el.dataset.i]; open(`<h2>${esc(s.id)}</h2><p class="hint">사람이 볼 것: ${esc(s.human_check)}</p><h3>답</h3><blockquote>${esc(s.reply || "(글 없음)")}</blockquote>${s.tool_args?.length ? `<h3>도구 인자</h3><blockquote>${esc(JSON.stringify(s.tool_args, null, 2))}</blockquote>` : ""}<h3>경로 기록</h3><blockquote>${esc(JSON.stringify(s.trace, null, 2))}</blockquote>`); };
    el.addEventListener("click", show);
    el.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); show(); } });
  });
}

// ---------- 받아쓰기 ----------
async function sttUsage() {
  const rows = await api("/api/stt-usage");
  $("#stt-usage").innerHTML = table([
    { t: "날짜", f: (r) => esc(r.day) }, { t: "조각", r: 1, f: (r) => num(r.chunks) }, { t: "받아쓴 오디오", r: 1, f: (r) => sec(r.audio_sec) },
    { t: "실패 조각", r: 1, f: (r) => (r.failed ? `<span class="chip bad">${num(r.failed)}</span>` : "0") },
    { t: "조각 평균 처리", r: 1, f: (r) => ms(r.avg_ms) }], [...rows].reverse(), { empty: "아직 받아쓴 기록이 없다." });
}
async function stt() {
  sttUsage().catch((e) => { $("#stt-usage").innerHTML = `<p class="hint">불러오지 못함 — ${esc(e.message)}</p>`; });
  const rows = await api("/api/stt");
  const pct = (v) => (v == null ? "—" : `${(v * 100).toFixed(1)}%`);
  const len = (s) => (s == null ? "—" : `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, "0")}`);
  $("#stt-table").innerHTML = table([
    { t: "실행", f: (r) => esc(r.at) }, { t: "엔진", f: (r) => esc(r.engine) }, { t: "녹음", f: (r) => esc(r.audio) },
    { t: "길이", r: 1, f: (r) => len(r.duration) }, { t: "CER", r: 1, f: (r) => pct(r.cer) },
    { t: "처리 시간 비율", r: 1, f: (r) => (r.rtf == null ? "—" : r.rtf.toFixed(3)) },
    { t: "실패 조각", r: 1, f: (r) => num(r.failed) }, { t: "메모", f: (r) => esc(r.error || r.gpu_note || "") },
  ], rows, { empty: "아직 올린 결과가 없다. scripts/compare_stt.py --upload", onRow: true });
  document.querySelectorAll("#stt-table tbody tr").forEach((tr, i) => {
    tr.tabIndex = 0;
    const show = async () => {
      const r = rows[i], d = await api(`/api/stt/${encodeURIComponent(r.file)}`);
      const run = (d.runs || []).find((x) => x.engine === r.engine && x.audio === r.audio) || {};
      open(`<h2>${esc(r.engine)} · ${esc(r.audio)}</h2><p class="hint">커밋 ${esc(d.meta?.commit || "?")} · ${esc(d.meta?.gpu_note || "GPU 메모 없음")}</p><blockquote>${esc(run.text || "(없음)")}</blockquote>`);
    };
    tr.addEventListener("click", show);
    tr.addEventListener("keydown", (e) => { if (e.key === "Enter") show(); });
  });
}

// ---------- 호출과 토큰 ----------
let group = "task";
async function calls() {
  const days = await api("/api/tokens?group=day");
  chart("ch-days", { type: "bar", data: { labels: days.map((d) => d.key.slice(5)), datasets: [
    { label: "입력", data: days.map((d) => d.prompt), backgroundColor: css("--accent") },
    { label: "출력", data: days.map((d) => d.completion), backgroundColor: css("--warn") }] },
    options: { maintainAspectRatio: false, scales: { x: { stacked: true }, y: { stacked: true } } } });
  await groupTable();
  const top = await api("/api/top?n=8");
  $("#top-table").innerHTML = table([{ t: "시각", f: (r) => esc(kst(r.ts)) }, { t: "누가", f: (r) => esc(r.account) }, { t: "작업", f: (r) => esc(r.task) }, { t: "토큰", r: 1, f: (r) => num(r.total_tokens) }], top);
  await callTable();
}
async function groupTable() {
  const rows = await api(`/api/tokens?group=${group}`);
  const name = (k) => (group === "role" ? ROLE[k] || k : group === "kind" ? KIND[k] || k : group === "task" ? k.replace(/^node\//, "노드 ").replace(/^manager\//, "매니저 ") : k);
  $("#group-table").innerHTML = table([{ t: "묶음", f: (r) => esc(name(r.key)) }, { t: "호출", r: 1, f: (r) => num(r.calls) }, { t: "입력", r: 1, f: (r) => num(r.prompt) }, { t: "출력", r: 1, f: (r) => num(r.completion) }, { t: "합계", r: 1, f: (r) => num(r.total) }], rows);
}
async function callTable() {
  const q = new URLSearchParams([...new FormData($("#call-filter"))].filter(([, v]) => v));
  q.set("limit", "60");
  const rows = await api(`/api/calls?${q}`);
  $("#call-table").innerHTML = table([
    { t: "시각", f: (r) => esc(kst(r.ts)) }, { t: "누가", f: (r) => (r.account === "모름" && r.role === "모름" ? `<span class="hint">모름(머리말 없음)</span>` : `${esc(r.account)} <span class="hint">${esc(ROLE[r.role] || r.role)}</span>`) },
    { t: "종류", f: (r) => `<span class="chip plain">${esc(KIND[r.kind] || r.kind)}</span>` },
    { t: "작업", f: (r) => esc(r.task) }, { t: "양", r: 1, f: (r) => esc(amount(r)) },
    { t: "첫 응답", r: 1, f: (r) => ms(r.ttft_ms) }, { t: "전체", r: 1, f: (r) => ms(r.total_ms) },
    { t: "상태", f: (r) => `<span class="chip ${r.status === "ok" ? "ok" : "bad"}">${esc(r.status)}</span>` }], rows, { onRow: true });
  document.querySelectorAll("#call-table tr.click").forEach((tr) => tr.addEventListener("click", () => {
    const r = rows[+tr.dataset.i];
    open(`<h2>호출 #${esc(r.id)} · ${esc(KIND[r.kind] || r.kind)} · ${esc(r.task)}</h2><dl class="kv"><dt>시각</dt><dd>${esc(kst(r.ts))}</dd><dt>누가</dt><dd>${esc(r.account)} (${esc(ROLE[r.role] || r.role)}) · ${esc(r.client)}</dd><dt>대화</dt><dd>${esc(r.conversation)}</dd><dt>모델</dt><dd>${esc(r.model)}</dd><dt>양</dt><dd>${esc(amount(r))}</dd><dt>시간</dt><dd>첫 응답 ${ms(r.ttft_ms)} · 전체 ${ms(r.total_ms)}</dd>${r.error ? `<dt>오류</dt><dd>${esc(r.error)}</dd>` : ""}</dl><h3>보낸 것 앞부분</h3><blockquote>${esc(r.prompt_head || (r.kind === "stt" ? "(녹음은 남기지 않음)" : "(저장 안 함)"))}</blockquote><h3>받은 것 앞부분</h3><blockquote>${esc(r.reply_head || (r.kind === "llm" ? "(저장 안 함)" : "(남기지 않음)"))}</blockquote>${r.conversation && r.conversation !== "모름" ? `<button class="linkish" type="button" id="open-conv">이 대화 전체 보기</button>` : ""}`);
    $("#open-conv")?.addEventListener("click", () => conversationView(r.conversation));
  }));
}

// ---------- 대화 ----------
function callLine(c) {
  return `<details class="call"><summary><span>${esc(kst(c.ts))}</span><span class="chip plain">${esc(KIND[c.kind] || c.kind)}</span><span>${esc(c.task)}</span><span class="hint" style="margin:0">${esc(amount(c))} · ${ms(c.total_ms)}</span><span class="chip ${c.status === "ok" ? "ok" : "bad"}">${esc(c.status)}</span></summary>
    <blockquote>보낸 것: ${esc(c.prompt_head || "—")}</blockquote><blockquote>받은 것: ${esc(c.reply_head || "—")}</blockquote>${c.error ? `<blockquote>오류: ${esc(c.error)}</blockquote>` : ""}</details>`;
}
function turnBlock(t) {
  const tools = (t.tools || []).map((x) => `<div class="tool ${x.ok === false || x.approval === false ? "bad" : x.ok ? "ok" : ""}"><strong>${esc(x.name)}</strong>
    <span class="hint" style="margin:0">${x.approval === false ? "승인 거절" : x.approval ? "승인 카드" : ""} ${x.ok == null ? "결과 전 끊김" : x.ok ? "성공" : "실패"}</span>
    <div>넘긴 값: <code>${esc(x.args_head || "—")}</code></div><div>결과: <code>${esc(x.result_head || "—")}</code></div></div>`).join("");
  return `<section class="turn"><div class="path"><strong>${esc(kst(t.ts))}</strong><span class="chip ${t.result === "ok" ? "ok" : "bad"}">${esc(RESULT[t.result] || t.result)}</span>
      <span class="chip plain">${esc(t.intent || "—")}</span><span class="arrow">→</span><span class="chip plain">${esc(NODE[t.node] || t.node || "—")}</span></div>
    <dl class="meta"><dt>누가</dt><dd>${esc(t.account)} (${esc(ROLE[t.role] || t.role || "—")}) · ${esc(t.client)}</dd><dt>사람 말</dt><dd>${esc(t.text || "—")}</dd>
      <dt>모델 호출</dt><dd>${num(t.llm_calls)}번 · 걸린 시간 ${ms(t.ms)}</dd>${t.missing?.length ? `<dt>빠진 정보</dt><dd>${esc(t.missing.join(", "))}</dd>` : ""}${t.error ? `<dt>오류</dt><dd>${esc(t.error)}</dd>` : ""}</dl>
    ${tools ? `<h4>도구</h4>${tools}` : ""}<h4>이 턴의 모델 호출</h4>${t.calls.length ? t.calls.map(callLine).join("") : `<p class="hint">기록된 호출이 없다.</p>`}</section>`;
}
async function conversationView(id) {
  const d = await api(`/api/conversations/${encodeURIComponent(id)}`);
  open(`<h2>대화 ${esc(id)}</h2><p class="hint">턴 ${num(d.turns.length)}개 · 턴 밖 호출 ${num(d.other_calls.length)}개. 호출 줄을 누르면 보낸 것 · 받은 것 앞부분이 열린다.</p>
    ${d.turns.map(turnBlock).join("") || `<p class="hint">이 대화의 경로 기록이 없다(경로 기록을 올리기 전의 대화이거나 CALL_LOG_URL 이 없는 호스트).</p>`}
    ${d.other_calls.length ? `<h3>턴 밖 호출</h3>${d.other_calls.map(callLine).join("")}` : ""}`);
}
async function turnsPage() {
  const q = new URLSearchParams({ limit: "60" });
  if ($("#turn-result").value) q.set("result", $("#turn-result").value);
  const rows = await api(`/api/turns?${q}`);
  $("#turn-table").innerHTML = table([
    { t: "시각", f: (r) => esc(kst(r.ts)) }, { t: "누가", f: (r) => `${esc(r.account)} <span class="hint">${esc(ROLE[r.role] || r.role || "")}</span>` },
    { t: "보낸 쪽", f: (r) => esc(r.client) }, { t: "사람 말", f: (r) => esc(String(r.text || "").slice(0, 40)) },
    { t: "경로", f: (r) => `${esc(r.intent || "—")} → ${esc(NODE[r.node] || r.node || "—")}` },
    { t: "도구", r: 1, f: (r) => num((r.tools || []).length) }, { t: "모델 호출", r: 1, f: (r) => num(r.llm_calls) },
    { t: "걸린 시간", r: 1, f: (r) => ms(r.ms) },
    { t: "결과", f: (r) => `<span class="chip ${r.result === "ok" ? "ok" : "bad"}">${esc(RESULT[r.result] || r.result)}</span>` }],
    rows, { onRow: true, empty: "아직 올라온 경로 기록이 없다. 호스트 host/.env 에 CALL_LOG_URL 이 있어야 올라온다." });
  document.querySelectorAll("#turn-table tr.click").forEach((tr) => {
    tr.tabIndex = 0;
    const go = () => conversationView(rows[+tr.dataset.i].conversation);
    tr.addEventListener("click", go);
    tr.addEventListener("keydown", (e) => { if (e.key === "Enter") go(); });
  });
}

// ---------- 시스템 ----------
async function system() {
  const { records } = await api(`/api/system?hours=${$("#hours").value}`);
  const labels = records.map((r) => kst(r.ts));
  const ids = [...new Set(records.flatMap((r) => r.gpus.map((g) => g.i)))];
  const palette = [css("--accent"), css("--warn"), css("--pass"), css("--fail")];
  const line = (key) => ({ labels, datasets: ids.map((i, k) => ({ label: `GPU ${i}`, data: records.map((r) => r.gpus.find((g) => g.i === i)?.[key] ?? null), borderColor: palette[k % 4], backgroundColor: palette[k % 4], pointRadius: 0, borderWidth: 2, spanGaps: true })) });
  const opts = { maintainAspectRatio: false, interaction: { mode: "index", intersect: false }, scales: { x: { ticks: { maxTicksLimit: 6 } } } };
  chart("ch-mem", { type: "line", data: line("used"), options: opts });
  chart("ch-power", { type: "line", data: line("power_w"), options: opts });
  chart("ch-temp", { type: "line", data: line("temp_c"), options: opts });
  const last = records.at(-1);
  requestTable().catch((e) => { $("#req-table").innerHTML = `<p class="hint">불러오지 못함 — ${esc(e.message)}</p>`; });
  $("#sys-now").innerHTML = last ? `<dl class="kv"><dt>기록 시각</dt><dd>${esc(kst(last.ts))}</dd><dt>서버 RAM</dt><dd>${num(last.ram.avail_mib)} / ${num(last.ram.total_mib)} MiB 남음</dd><dt>GPU 프로세스</dt><dd>${num(last.procs)}개(다른 사람 것 포함)</dd><dt>우리 컨테이너</dt><dd>${Object.entries(last.oct3).map(([k, v]) => `${esc(k)} <span class="chip ${v === "running" ? "ok" : "bad"}">${esc(v)}</span>`).join(" ") || "없음(모두 꺼짐)"}</dd></dl>` : `<p class="hint">기록이 없다.</p>`;
}

async function requestTable() {
  const rows = await api(`/api/requests?limit=100${$("#req-errors").checked ? "&errors=true" : ""}`);
  $("#req-table").innerHTML = table([
    { t: "시각", f: (r) => esc(kst(r.ts)) }, { t: "누가", f: (r) => esc(r.account ?? "로그인 전 · 토큰 틀림") },
    { t: "요청", f: (r) => `${esc(r.method)} ${esc(r.path)}` },
    { t: "결과", f: (r) => `<span class="chip ${r.status < 400 ? "ok" : "bad"}">${esc(r.status)}</span>` }, { t: "걸린 시간", r: 1, f: (r) => ms(r.ms) }],
    rows, { empty: "요청 기록이 없다(서버 호스트가 꺼져 있었거나 기록 파일이 없다)." });
}

// ---------- 화면 전환 ----------
const loaders = { overview, scenarios, stt, calls, turns: turnsPage, system, training: async () => {} };
async function show() {
  const view = (location.hash || "#overview").slice(1);
  const name = loaders[view] ? view : "overview";
  document.querySelectorAll("section[data-page]").forEach((s) => { s.hidden = s.dataset.page !== name; });
  document.querySelectorAll(".rail a").forEach((a) => (a.dataset.view === name ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
  $("#title").textContent = TITLES[name];
  $("#status").textContent = "불러오는 중…";
  try { await loaders[name](); $("#status").textContent = `${new Date().toLocaleTimeString("ko-KR")} 기준`; }
  catch (e) { $("#status").textContent = `불러오지 못함 — ${e.message}`; }
}
window.addEventListener("hashchange", show);
$("#run-select").addEventListener("change", scenarios);
$("#hours").addEventListener("change", system);
$("#turn-result").addEventListener("change", turnsPage);
$("#req-errors").addEventListener("change", requestTable);
$("#call-filter").addEventListener("submit", (e) => { e.preventDefault(); callTable(); });
$("#group-tabs").addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (!b) return;
  group = b.dataset.g; document.querySelectorAll("#group-tabs button").forEach((x) => x.setAttribute("aria-selected", x === b)); groupTable();
});
$("#theme").addEventListener("click", () => {
  const dark = document.documentElement.dataset.theme ? document.documentElement.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  document.documentElement.dataset.theme = dark ? "light" : "dark";
  try { localStorage.setItem("dash-theme", document.documentElement.dataset.theme); } catch {}
  show();
});
try { const t = localStorage.getItem("dash-theme"); if (t) document.documentElement.dataset.theme = t; } catch {}
window.addEventListener("load", show);
setInterval(() => { if ((location.hash || "#overview") === "#overview") overview().catch(() => {}); }, 30000);
