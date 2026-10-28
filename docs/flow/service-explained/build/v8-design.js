// 디자인 고르기 — 오른쪽 위 «디자인» 드롭다운(docs/flow/DESIGN.md). 위쪽 탭(정보 화면 메뉴)과 별개로, 같은 화면을 다른 모양으로 본다.
// 흐름 지도(기본): 지금 흐름 그림 · 비교표: 흐름 그림 자리에 단계 표 · 문서 3단: 상세를 오른쪽에 고정 · 잡지형: 흰 바탕 · 가는 선
(function () {
  const DESIGNS = ['flow', 'matrix', 'docs', 'editorial'];
  const sel = document.getElementById('design');
  let design = 'flow';
  try { design = localStorage.getItem('service-design') || 'flow'; } catch (e) {}
  if (!DESIGNS.includes(design)) design = 'flow';

  // 비교표: 흐름 그림(SVG) 대신 같은 단계를 표로. 줄을 누르면 아래 상세가 그 단계로 바뀐다
  function stepTable() {
    if (design !== 'matrix' || state.page !== 'flows') return;
    const box = document.querySelector('.diagram-card .flow-scroll');
    if (!box) return;
    const steps = variant(byId(state.scene), state.outcome);
    const who = { human: '사람', code: '코드', ai: 'AI' };
    box.innerHTML = `<table class="step-table"><thead><tr><th>번호</th><th>누가</th><th>단계</th><th>하는 일</th></tr></thead><tbody>` +
      steps.map((s, i) => `<tr class="step-row" data-row="${i}" aria-selected="${i === state.step}" tabindex="0"><td>${String(i + 1).padStart(2, '0')}</td>` +
        `<td><span class="who ${s.kind}">${who[s.kind] || esc(s.kind)}</span></td><td><b>${esc(s.title)}</b></td><td>${(s.lines || []).map(esc).join(' · ')}</td></tr>`).join('') +
      `</tbody></table>`;
  }
  function markRow() { document.querySelectorAll('.step-row').forEach((r) => r.setAttribute('aria-selected', String(Number(r.dataset.row) === state.step))); }

  // 다시 그릴 때마다 표를 붙인다(화면 전환 · 상황 · 결과 바꾸기 모두 render 나 flowPage 를 거친다)
  const baseRender = render, baseFlow = flowPage, baseInspector = inspector;
  render = function () { baseRender(); stepTable(); };
  flowPage = function () { baseFlow(); stepTable(); };
  inspector = function () { baseInspector(); markRow(); };

  document.addEventListener('click', (e) => {
    const r = e.target.closest('.step-row'); if (!r) return;
    state.step = Number(r.dataset.row); inspector();
  });
  document.addEventListener('keydown', (e) => {
    const r = e.target.closest && e.target.closest('.step-row');
    if (r && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); state.step = Number(r.dataset.row); inspector(); }
  });

  function setDesign(d) {
    design = d; document.body.dataset.design = d; if (sel) sel.value = d;
    try { localStorage.setItem('service-design', d); } catch (e) {}
    render();
  }
  if (sel) sel.addEventListener('change', (e) => setDesign(e.target.value));
  document.body.dataset.design = design; if (sel) sel.value = design;
  render();
})();
