const archColors={...colors,model:['#e3f5ef','#3c9c80','#1d5e4c','모델'],plain:['#f6f8fb','#9fb3c6','#4d6680','']};
function archBox(x,y,w,h,kind,title,sub='',sub2=''){const co=archColors[kind];const mid=x+w/2,lines=[sub,sub2].filter(Boolean),top=y+h/2-(lines.length?10*lines.length:0);return `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="10" fill="${co[0]}" stroke="${co[1]}" stroke-width="1.3"/><text x="${mid}" y="${top+6}" text-anchor="middle" font-size="16" font-weight="700" fill="#203347">${esc(title)}</text>${lines.map((t,i)=>`<text x="${mid}" y="${top+30+i*20}" text-anchor="middle" font-size="13" fill="${co[2]}">${esc(t)}</text>`).join('')}`;}
const archArrow=(x1,y1,x2,y2)=>`<path d="M${x1} ${y1}L${x2} ${y2}" fill="none" stroke="#7e92a5" stroke-width="1.6" marker-end="url(#arch-arrow)"/>`;
const archDefs='<defs><marker id="arch-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0 0L10 5L0 10Z" fill="#7e92a5"/></marker></defs>';
function archLegend(y){return [['ai','LLM을 쓰는 곳'],['model','모델이 도는 곳'],['code','코드 · 외부'],['human','사람']].map(([k,t],i)=>`<rect x="${20+i*190}" y="${y}" width="16" height="16" rx="4" fill="${archColors[k][0]}" stroke="${archColors[k][1]}"/><text x="${44+i*190}" y="${y+13}" font-size="13" fill="#3e5870">${t}</text>`).join('');}
function archStructure(){let s=`<svg class="route-svg" role="img" aria-label="앱 · 호스트 · 모델 서버 · 작업 도구 구조" viewBox="0 0 1000 640" xmlns="http://www.w3.org/2000/svg">${archDefs}`;
 s+=archBox(20,20,960,64,'human','앱 (Flutter · Windows)','팀 채팅 · 승인 카드 · 설정(내 PC의 토큰)');
 s+=archArrow(500,84,500,122);
 s+=`<rect x="20" y="126" width="960" height="300" rx="16" fill="none" stroke="#9fb3c6" stroke-width="1.3" stroke-dasharray="6 5"/><text x="40" y="154" font-size="15" font-weight="700" fill="#203347">호스트 (FastAPI · agent_host) — 내 PC 또는 팀 서버</text>`;
 s+=archBox(40,170,450,64,'ai','@매니저 창구','의도 분류 · 되묻기 · 범위 안내');
 s+=archBox(510,170,450,64,'code','코드','관련 항목 찾기(낱말 비교) · 허용 도구 · 승인 검사');
 [['접수 담당','이슈 초안'],['통역 담당','쉬운 말 · 바꿀 때 영향'],['회의 서기','회의록 · 할 일'],['보고 담당','직군별 진행 표']].forEach(([t,b],i)=>{s+=archBox(40+i*232,252,224,64,'ai',t,b);});
 s+=archBox(40,334,920,72,'model','CPU 모델','PaddleOCR — 캡처 속 글자 읽기','sherpa-onnx(pyannote + 3D-Speaker) — 녹음의 화자 구분');
 s+=archArrow(260,426,260,470);s+=archArrow(740,426,740,470);
 s+=archBox(20,474,480,96,'model','모델 서버 (GPU 1 · vLLM)','게이트웨이(호출 기록) → Qwen3-VL-8B AWQ','Whisper large-v3-turbo(받아쓰기)');
 s+=archBox(520,474,460,96,'code','작업 도구','GitHub · Jira · Notion · Confluence · Slack','팀원마다 자기 도구 · 토큰은 각자 PC');
 s+=archLegend(596);return s+'</svg>';}
const archSteps=[
 ['human','사람이 @매니저에게 말한다','팀 채팅 · 캡처 · 녹음 첨부',null],
 ['code','첨부를 글로 바꾼다','녹음이면 분류 없이 회의 서기로',['model','PaddleOCR · Whisper','캡처 장당 9~16초']],
 ['code','관련 이슈를 찾는다','최근 100개에서 낱말 비교(임베딩은 설정 시)',['plain','기본은 모델 없음','벡터 DB 아님']],
 ['ai','창구가 맡을 직원을 고른다','확신 0.6 미만이면 되묻기',['model','Qwen 1회째','0.2~0.9초']],
 ['ai','빠진 정보를 확인한다','접수 담당만 · 빠지면 고정 질문',['model','Qwen 2회째','0.2초']],
 ['ai','직원이 도구를 요청한다','직원별 지시문 · 허용 도구만',['model','Qwen 3회째','0.3~1.3초']],
 ['human','승인 카드 뒤에 실행한다','GitHub 등에 이슈 · 회의록',['plain','모델 없음','사람이 승인']],
 ['ai','결과를 직군 말투로 답한다','진행 표의 상태는 코드가 바꿈',['model','Qwen 4회째','0.4~4.5초']]];
function archSequence(){const h=64,gap=22,top=20;let s=`<svg class="route-svg" role="img" aria-label="메시지 한 개의 처리 순서와 단계별 모델" viewBox="0 0 1000 ${top+archSteps.length*(h+gap)+40}" xmlns="http://www.w3.org/2000/svg">${archDefs}`;
 archSteps.forEach(([k,t,b,m],i)=>{const y=top+i*(h+gap);s+=archBox(20,y,640,h,k,`${i+1}. ${t}`,b);if(m)s+=archBox(690,y,290,h,m[0],m[1],m[2]);if(i)s+=archArrow(340,y-gap,340,y-2);});
 return s+archLegend(top+archSteps.length*(h+gap)+4)+'</svg>';}
function archPage(){const rows=[['접수 담당','1 ~ 8단계 전부','4 ~ 5번','있음'],['통역 담당','분류 → 관련 이슈 찾기 → 쉬운 말과 영향 설명','3번','없음'],['회의 서기','화자 구분 · 받아쓰기 → 분류 없이 회의록 · 할 일','2번','있음'],['보고 담당','분류 → 조회 → 코드가 쉬운 상태로 바꾼 표로 답','3번','진행 보고만']];
 $('main').innerHTML=`<div class="reference-page"><div class="overview-intro"><div class="eyebrow">앱 구조</div><h1>모델은 어디서 돌고, 말 한마디는 몇 번 모델을 부르나</h1><p>대화 모델은 하나다. 창구와 직원은 같은 모델을 서로 다른 지시문과 허용 도구로 부른다. 소리와 이미지는 별도 모델이 먼저 글로 바꾼다. 쓰기 작업은 사람이 승인한 뒤에만 실행된다.</p><div class="scope-note">시간은 2026-10-28 서버 시험(GPU 1에 Qwen3-VL-8B AWQ · Whisper turbo를 켜고 시나리오 6개 · 데모 캡처 3장 · 32초 합성 녹음)에서 잰 값이다. 코드 기본값(Qwen3-8B)과 다르며, 서버 호스트의 모델 설정은 팀이 맞춰야 한다.</div></div><h2>어디서 무엇이 도나</h2><div class="diagram-card"><div class="flow-scroll">${archStructure()}</div></div><h2>말 한마디의 처리 순서 — 접수 담당 요청 기준</h2><div class="diagram-card"><div class="flow-scroll">${archSequence()}</div></div><h2>직원마다 거치는 단계</h2><table class="arch-table"><thead><tr><th>직원</th><th>거치는 단계</th><th>대화 모델 호출</th><th>승인 카드</th></tr></thead><tbody>${rows.map(r=>`<tr>${r.map(c=>`<td>${esc(c)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;}
