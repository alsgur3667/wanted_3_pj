// 단계 카드 — 흐름 그림의 단계에 마우스를 올리거나(키보드는 초점) 누르면 입력 · 처리 · 결과 · 예시 · 함수 · 지시문을 보인다.
// 누르면 카드가 남고, 바깥을 누르거나 Esc로 닫는다. 자세한 설명과 코드 근거는 지금처럼 오른쪽 패널에 있다.
(()=>{
 const box=document.createElement('div');box.id='step-card';box.setAttribute('role','tooltip');box.hidden=true;document.body.appendChild(box);
 const kindName={ai:'AI 모델',code:'코드',human:'사람'};
 let pinned=null,shown=null,hideTimer=0;
 const row=(label,value)=>value?`<div class="sc-row"><div class="sc-label">${label}</div><div class="sc-value">${value}</div></div>`:'';
 function modelOf(s){if(s.kind!=='ai')return null;const k=s.llm?'llm':(s.engine||s.modelKey);return k&&typeof modelDefaults!=='undefined'?modelDefaults[k]:null;}
 function html(s,i,n){
  const c=s.card||{},fn=c.fn?(c.fn.name||[]).map(n=>`<code>${esc(n)}()</code>`).join(' ')+`<br><span class="sc-path">${esc(c.fn.where)}</span>`:null;
  const prompt=c.prompt?`<code>${esc(c.prompt.id)}</code> · ${esc(c.prompt.name)}<br><span class="sc-path">${esc(c.prompt.where)}</span>`:null;
  return `<div class="sc-head"><span class="sc-kind k-${s.kind}">${kindName[s.kind]||s.kind}</span><span class="sc-count">${i+1} / ${n}</span></div><h4>${esc(s.title)}</h4>`
   +row('입력',c.in&&esc(c.in))+row('처리',esc((s.lines||[]).join(' · ')))+row('결과',c.out&&esc(c.out))+row('예시',c.ex&&esc(c.ex))
   +row('모델',modelOf(s)&&esc(modelOf(s)))+row('함수 · 위치',fn)+row('지시문',prompt)
   +`<p class="sc-foot">${pinned!==null?'바깥을 누르거나 Esc로 닫기':'누르면 카드 유지 · Esc로 닫기'} · 자세한 설명은 오른쪽 패널</p>`;
 }
 function show(node){
  const steps=variant(byId(state.scene),state.outcome),i=Number(node.dataset.step),s=steps[i];if(!s)return;
  clearTimeout(hideTimer);shown=i;box.innerHTML=html(s,i,steps.length);box.hidden=false;
  const r=node.getBoundingClientRect(),w=box.offsetWidth,h=box.offsetHeight,gap=12;
  let x=r.right+gap;if(x+w>innerWidth-8)x=r.left-gap-w;if(x<8)x=Math.max(8,Math.min(innerWidth-w-8,r.left));
  let y=Math.min(Math.max(8,r.top),innerHeight-h-8);if(x===Math.max(8,Math.min(innerWidth-w-8,r.left))&&r.left-gap-w<8)y=r.bottom+gap+h<innerHeight?r.bottom+gap:Math.max(8,r.top-gap-h);
  box.style.left=x+'px';box.style.top=y+'px';
 }
 function hide(){pinned=null;shown=null;box.hidden=true;}
 document.addEventListener('mouseover',e=>{const n=e.target.closest('.flow-node');if(n&&pinned===null)show(n);});
 document.addEventListener('mouseout',e=>{const n=e.target.closest('.flow-node');if(!n||pinned!==null||n.contains(e.relatedTarget))return;hideTimer=setTimeout(()=>{if(pinned===null&&!box.matches(':hover'))hide();},150);});
 box.addEventListener('mouseleave',()=>{if(pinned===null)hide();});
 document.addEventListener('focusin',e=>{const n=e.target.closest('.flow-node');if(n&&pinned===null)show(n);});
 document.addEventListener('click',e=>{const n=e.target.closest('.flow-node');if(n){pinned=Number(n.dataset.step);requestAnimationFrame(()=>{const again=document.querySelector(`.flow-node[data-step="${pinned}"]`);if(again)show(again);});return;}if(!box.contains(e.target))hide();});
 document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!box.hidden)hide();});
 addEventListener('scroll',()=>{if(pinned===null)hide();},true);
})();
