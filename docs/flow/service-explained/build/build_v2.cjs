const fs=require('fs'),path=require('path'),crypto=require('crypto');
// 이 파일의 위치를 기준으로 찾으므로 실행 폴더와 팀원 PC 경로에 의존하지 않는다.
const BUILD=__dirname;
const ROOT=path.resolve(BUILD,'../../../..');
const OUT=path.resolve(BUILD,'..');
const REVIEW_DATE='2026.10.30';
const target=path.join(OUT,'ai-service-explained.html');
const backup=path.join(BUILD,'ai-service-explained-v1.html');
const old=fs.readFileSync(backup,'utf8');
const manifestPath=path.join(BUILD,'source-manifest.json');
const manifest=JSON.parse(fs.readFileSync(manifestPath,'utf8'));
const SNAP=Object.fromEntries(manifest.map(({path:file})=>[file,fs.readFileSync(path.join(ROOT,file),'utf8').replace(/\r\n/g,'\n')]));
const hashes=Object.entries(SNAP).map(([file,text])=>({path:file,sha256:crypto.createHash('sha256').update(text).digest('hex')}));
const changed=hashes.filter((entry,i)=>entry.sha256!==manifest[i].sha256);
if(changed.length&&!process.argv.includes('--refresh-manifest'))throw new Error('source-manifest.json 기준과 코드가 다릅니다: '+changed.map(x=>x.path).join(', ')+'\nREADME에 따라 moved 표와 설명을 확인한 뒤 --refresh-manifest로 다시 실행하세요.');
const legacy={};for(const id of ['roles','claims','limits','evidence']){legacy[id]=old.match(new RegExp('<section id="'+id+'">[\\s\\S]*?<\\/section>'))?.[0]||'';}
legacy.overview=(old.match(/<figure id="figure-1">[\s\S]*?<\/figure>/)?.[0]||'').replace('<figure id="figure-1">','<figure class="overview-figure">');
const O='host/agent_host/orchestrator.py',F='host/agent_host/flow.py',T='host/agents/tracker/agent.py',G='host/agent_host/trackers.py',M='host/agent_host/minutes.py',C='app/lib/state/chat_controller.dart',A='host/agent_host/api.py',FF='host/agents/fileflow/agent.py',ST='host/agent_host/transcribe.py';
const evidence={};
// 호출부의 줄 번호는 2026-10-27 마지막 분석본 좌표다.
// moved: {파일: {'기준 시작:끝': [현재 시작, 현재 끝]}}. 없는 범위는 같은 번호를 쓴다.
const MOVED = {
  "app/lib/state/chat_controller.dart": {
    "166:171": [
      169,
      174
    ],
    "431:468": [
      486,
      523
    ],
    "465:479": [
      520,
      534
    ],
    "490:507": [
      545,
      562
    ]
  },
  "host/agent_host/__main__.py": {
    "35:39": [
      37,
      46
    ]
  },
  "host/agent_host/api.py": {
    "361:373": [
      386,
      398
    ],
    "361:384": [
      386,
      409
    ]
  },
  "host/agent_host/flow.py": {
    "207:250": [
      152,
      170
    ],
    "219:250": [
      181,
      188
    ],
    "239:250": [
      130,
      137
    ],
    "253:264": [
      198,
      209
    ],
    "290:299": [
      152,
      160
    ],
    "302:310": [
      163,
      169
    ],
    "326:333": [
      181,
      188
    ]
  },
  "host/agent_host/llm.py": {
    "68:106": [
      69,
      108
    ]
  },
  "host/agent_host/orchestrator.py": {
    "90:109": [
      132,
      151
    ],
    "104:141": [
      146,
      184
    ],
    "110:124": [
      152,
      166
    ],
    "110:150": [
      152,
      200
    ],
    "129:141": [
      172,
      184
    ],
    "147:150": [
      190,
      200
    ],
    "151:160": [
      201,
      217
    ],
    "163:168": [
      206,
      211
    ],
    "184:187": [
      243,
      253
    ],
    "184:231": [
      243,
      322
    ],
    "195:231": [
      269,
      322
    ],
    "202:206": [
      254,
      258
    ],
    "215:217": [
      249,
      251
    ],
    "232:237": [
      297,
      302
    ],
    "255:263": [
      346,
      354
    ],
    "265:277": [
      363,
      375
    ],
    "384:428": [
      483,
      535
    ],
    "407:428": [
      514,
      535
    ],
    "423:433": [
      530,
      542
    ],
    "435:449": [
      544,
      558
    ],
    "437:443": [
      502,
      508
    ]
  },
  "host/agent_host/plainwords.py": {
    "12:51": [
      12,
      27
    ],
    "21:51": [
      12,
      27
    ]
  },
  "host/agent_host/project.py": {
    "42:60": [
      49,
      67
    ]
  },
  "host/agent_host/trackers.py": {
    "113:117": [
      121,
      125
    ],
    "119:140": [
      127,
      153
    ],
    "142:153": [
      155,
      166
    ],
    "329:345": [
      406,
      439
    ]
  },
  "host/agents/tracker/agent.py": {
    "41:48": [
      62,
      102
    ],
    "84:99": [
      136,
      149
    ],
    "118:129": [
      207,
      236
    ],
    "135:161": [
      187,
      204
    ],
    "149:171": [
      164,
      184
    ],
    "193:201": [
      300,
      308
    ],
    "193:205": [
      300,
      312
    ],
    "208:223": [
      315,
      330
    ],
    "208:231": [
      315,
      338
    ],
    "215:223": [
      322,
      330
    ],
    "219:223": [
      326,
      330
    ],
    "234:242": [
      341,
      349
    ],
    "243:249": [
      350,
      356
    ],
    "243:261": [
      350,
      368
    ],
    "249:261": [
      356,
      368
    ],
    "264:295": [
      383,
      415
    ],
    "280:295": [
      399,
      415
    ],
    "280:307": [
      399,
      428
    ],
    "298:305": [
      418,
      426
    ],
    "306:322": [
      427,
      444
    ],
    "316:325": [
      371,
      380
    ],
    "323:328": [
      445,
      453
    ]
  },
  "server/gateway/app.py": {
    "221:225": [
      248,
      252
    ]
  }
};
function moved(file,start,end){return MOVED[file]?.[start+':'+end]||[start,end];}
function source(file,start,end=start){
 [start,end]=moved(file,start,end);
 const id=file+':'+start+'-'+end;
 if(!evidence[id]){
  if(!(file in SNAP))throw new Error('source-manifest.json에 파일을 추가하세요: '+file);
  const lines=SNAP[file].split('\n');if(lines.at(-1)==='')lines.pop();
  if(!Number.isInteger(start)||!Number.isInteger(end)||start<1||end<start||end>lines.length)throw new Error('코드 근거 범위 오류: '+id);
  evidence[id]={file,start,end,text:lines.slice(start-1,end).map((v,i)=>String(start+i).padStart(4)+'  '+v).join('\n')};
 }
 return id;
}
function step(kind,title,lines,detail,file,start,end,extra={}){return {kind,title,lines,detail,refs:file?[source(file,start,end)]:[],llm:kind==='ai'?1:0,...extra};}
const withRef=(s,...r)=>{s.refs.push(source(...r));return s;};   // 10/28 코드 규칙처럼 나중에 더한 근거
const human=(example)=>step('human','사용자가 말을 보낸다',['@매니저에게 요청','아래 예시 문장을 전송'],example,C,431,468);
const prep=(local=false)=>{const s=step('code',local?'내 PC의 대화를 준비한다':'접수하고 관련 항목을 찾는다',local?['직군·대화 기록 준비','프로젝트 없으면 검색 생략']:['프로젝트·직군·대화 준비','낱말 겹침 최대 3개(임베딩은 설정 시)'],(local?'앱의 개인 대화는 내 PC 호스트로 간다. ':'')+'서버가 말을 저장한다. 팀 채팅에서는 @매니저가 있어야 답한다. 프로젝트·직군·채널 정보를 만들고, 프로젝트가 있으면 이슈가 있는 작업 도구(요청자의 도구, 비개발자면 이슈가 생기는 개발자 도구)에서 관련 항목을 미리 찾는다. 찾는 방법은 낱말 겹침이고, 임베딩 서버(EMBED_BASE_URL)를 설정하면 뜻이 가까운 항목을 먼저 넣는다(기본 꺼짐). 프로젝트가 없으면 검색을 건너뛴다. 검색 실패는 빈 목록으로 처리한다. 캡처가 있으면 OCR로 읽은 글을 모델 입력에 덧붙이며 그림 자체를 보내지는 않는다.',O,110,150);s.refs.push(source(O,255,263),source('host/agent_host/attachments.py',137,160));return s;};
const classify0=(node)=>step('ai','어떤 일인지 분류한다',[node+' 노드로 판단','도구 없이 JSON으로 답함'],'현재 메시지·직군·관련 항목을 보고 일 종류 하나와 확신도를 적는다. 분류 호출에는 작업 도구가 없다. 이 그림은 '+node+'로 분류된 경우다. 유효한 확신도가 0.6 미만이거나 답 형식이 깨지면 되묻기로 간다. 분류 뒤 코드 규칙이 결과를 바꿀 수 있다. 첨부 없이 «이거 좀 봐 주세요»처럼 가리키는 말과 부탁만 있으면 되묻기로, 목록을 묻는 말이고 보내기·만들기 말이 없으면 진행 답변으로 보낸다.',F,207,250);
const classify=(node)=>withRef(withRef(withRef(classify0(node),O,163,168),F,290,299),F,302,310);
const missing0=()=>step('ai','빠진 정보를 확인한다',['버그: 기기·재현·빈도','기능·디자인: 바라는 모습·화면'],'요청 정리이고 이 대화에서 아직 되묻지 않았을 때만 별도 모델 호출을 한다. 모델이 요청 종류와 이미 있는 정보 칸을 고르고, 코드가 필수 칸 중 빠진 것을 계산한다. 같은 사람이 앞서 보낸 말도 최근 3개까지 함께 받아 이미 말한 정보를 다시 묻지 않게 한다. 모델이 기기·빈도가 없다고 해도 글에 그 낱말(아이폰·크롬·매번·가끔 등)이 있으면 코드가 있는 것으로 본다.',F,219,250);
const missing=()=>withRef(withRef(missing0(),'host/prompts/missing/rules.yaml',37,39),F,326,333);
const searchRun=(found='번호·제목·상태·주소 반환')=>step('code','GitHub에서 낱말로 찾는다',['최근 이슈·PR 최대 100개',found],'서버가 허용 도구·입력값·설정을 확인하고 search_tasks를 실행한다. 제목·본문에 검색 낱말이 모두 있는 항목을 고른다. 닫힌 이슈·PR도 대상이다. 모델에는 번호·제목·상태·주소를 돌려준다. 승인 카드는 없다.',G,119,140,{toolExec:true});
const similarCode=(found='비슷한 이슈 · 없으면 «없음»')=>step('code','비슷한 이슈를 지시문에 넣는다',['접수 때 찾은 관련 항목',found],'요청 정리 노드는 검색 도구를 받지 않는다(판 5). 접수 단계에서 코드가 찾은 비슷한 이슈를 노드 지시문 끝에 «비슷한 이슈(코드가 찾음)»로 넣는다. 찾는 방법은 낱말 겹침이고, 임베딩 서버를 설정하면 뜻이 가까운 이슈를 먼저 더한다.',O,215,217);
const draft=()=>step('ai','이슈 칸을 채운다',['create_task 호출 요청','제목·종류·fields 칸 작성'],'모델이 제목, 종류(kind), 현상·환경·재현 방법 같은 fields 칸을 작성한다. 본문 모양은 코드가 팀 형식으로 만든다. 모르는 칸은 비워 두며 코드가 확인 필요로 채운다. 비슷한 이슈가 있으면 번호·상태를 알리되, 같은 일인지 묻지 않고 초안을 만든다. 같은 일인지는 승인 카드에서 사람이 정한다.','host/prompts/nodes/request/prompt.md',1,11);
const preview=(what='이슈 초안을 미리 보여 준다')=>step('code',what,['허용 도구·인자·설정 검사','외부에 쓰기 전에 카드 생성'],'서버가 도구와 인자를 검사한다. 미리보기 함수를 실행해 승인 카드 내용을 만든다. 이슈 초안에는 제목과 생성할 본문 전체, 비슷한 항목이 붙는다. fields가 있으면 코드가 앱 프로젝트 설정 → 팀 저장소 형식 → 기본 형식 순으로 본문 틀을 골라 채운다. fields 없이 body만 준 경우에는 그 본문을 쓴다. 미리보기 단계에서는 이슈를 생성하지 않는다.',O,384,428);
const approval=(detail='카드에 표시된 실행 내용과 대상을 보고 승인하거나 거절한다. 승인 결정이 오기 전에는 실제 실행 함수를 부르지 않는다.')=>step('human','승인 카드에서 결정한다',['승인하고 실행 / 거절','여기서는 승인을 선택한 경우'],detail,O,407,428,{approval:true});
const create=()=>withRef(step('code','새 이슈를 실제로 만든다',['개발자 작업 도구에 이슈','비개발자면 말한 사람 도구에 기록 1개 더'],'사람이 승인한 뒤 create_task가 create_item을 호출한다. 개발자가 말하면 그 사람의 작업 도구에 만든다. 비개발자가 말하면 개발자의 작업 도구(예: 현우의 GitHub)에 이슈를 만들고, 말한 사람의 도구(예: 지수의 Notion)에는 개발 쪽 이슈 링크를 담은 기록을 하나 더 남긴다. 기록을 못 남기면 «일부 남기지 못함»을 먼저 알린다. GitHub라면 제목과 본문을 POST /issues로 보낸다. 반환된 번호·주소를 대화의 도구 결과로 저장한다. 담당자를 지정하는 assignees는 보내지 않는다.',T,118,129,{toolExec:true,write:true}),T,149,171);
const answer=(title='실행 결과를 읽고 답한다',text='도구가 반환한 성공·실패와 번호·주소를 보고 답한다. 같은 직군 지시문과 노드 지시문을 계속 쓴다. 도구를 더 요청하지 않는 답이 나오면 끝난다. 전용 최종 다듬기 모델을 따로 부르지 않는다.')=>step('ai',title,['도구 결과를 받은 뒤 재호출','확인한 결과로 답변 작성'],text,O,195,231);
const show=(title='앱에 답과 결과가 보인다',detail='서버가 보내는 글 조각과 도구 결과를 앱이 화면에 반영한다. 이 경로에서는 더 요청한 도구가 없어 이번 턴을 끝낸다.')=>step('code',title,['답변·결과 표를 화면에 표시','이번 메시지 처리 종료'],detail,C,465,479,{terminal:true});
const queryStart=(example,node='status')=>[human(example),prep(),classify(node),node==='change'?step('ai','관련 결정을 검색하도록 요청한다',['search_tasks 호출 요청','관련 이슈·결정의 낱말 작성'],'통역 노드는 관련 이슈·결정을 먼저 찾아 근거를 확인하도록 지시한다. 모델이 검색 낱말을 작성해 도구를 요청한다. 검색은 낱말이 모두 든 항목만 찾으므로 핵심 낱말 하나(예: 쿠폰)로 먼저 찾고, 없으면 다른 낱말 하나로 한 번 더 찾게 한다. 이 첫 호출은 코드가 도구를 꼭 부르게 한다(tool_choice=required). 검색하지 않고 «찾아봤지만 없음»이라고 쓰는 일을 막는다.','host/prompts/nodes/change/prompt.md',1,14):step('ai','진행 상황 검색을 요청한다',['search_tasks 호출 요청','진행을 확인할 핵심 낱말 작성'],'진행 답변 노드에서 list_tasks·search_tasks로 조회하라는 지시를 받는다. 이 첫 호출은 코드가 도구를 꼭 부르게 한다(tool_choice=required). 이 경로는 모델이 낱말 검색을 고른 경우다.','host/prompts/nodes/status/prompt.md',1,11),searchRun()];
const scenes=[];
function add(id,group,label,title,example,steps,opts={}){if(steps.length>15)throw new Error(id+' '+steps.length);scenes.push({id,group,label,title,example,steps,...opts});}

add('request-new','request','정보가 충분한 새 요청','버그 신고가 새 이슈로 등록되기까지','@매니저 PC 크롬에서 로그인 버튼을 누르면 매번 반응이 없어요. 버그 이슈로 남겨 주세요.',[
human('기기·재현 방법·빈도가 있는 새 버그 요청을 보낸다. 기능·디자인 요청도 이 노드로 간다.'),prep(),classify('request'),missing(),similarCode(),draft(),preview(),approval(),create(),answer(),show()],{result:'개발자 작업 도구에 이슈 1개(비개발자가 말하면 말한 사람 도구에 기록 1개 더)',note:'정보가 충분한 예다. 비슷한 이슈는 코드가 미리 찾아 넣으므로 이 노드의 모델 호출은 생성 요청 → 답 두 번이다.'});
add('request-missing','request','정보가 빠진 요청','정보가 부족하면 이슈를 만들기 전에 묻는다','@매니저 쿠폰을 쓰면 금액이 이상해요.',[
human('기기·빈도 등 필수 정보가 빠진 버그 신고를 보낸다.'),prep(),classify('request'),missing(),step('code','정해 둔 질문을 만든다',['빠진 칸 중 두 가지까지','비슷한 항목을 함께 표시'],'모델이 새 질문 문장을 쓰는 것이 아니다. 코드가 빠진 칸을 정렬하고 준비된 질문 두 가지까지 골라 보낸다. 비슷한 항목이 있으면 먼저 보여 준다.',F,253,264),show('질문을 보내고 이번 턴을 끝낸다','아직 이슈를 만들지 않는다. 사람의 다음 메시지를 기다린다. 다음 메시지도 처음부터 분류하지만, 이미 되물었으므로 빠진 정보 모델 호출을 생략한다.')],{result:'채팅에 확인 질문만 남음 · GitHub 생성 없음',next:'request-reply',note:'버그는 기기·재현·빈도, 기능·디자인 요청은 바라는 모습·화면을 확인한다. 한 대화에서 빠진 정보를 되묻는 절차는 한 번만 한다.'});
add('request-reply','request','되물은 질문에 답한 뒤','사람의 추가 답변을 받아 이슈로 이어 간다','@매니저 아이폰이고 매번 그래요.',[
human('앞서 빠진 정보를 묻는 질문을 받은 뒤 추가 답변을 보낸다.'),prep(),{...classify('request 또는 chat/unclear'),lines:['현재 답변의 일 종류 판단','직전 질문의 답인지는 코드 확인']},step('code','직전 질문의 답으로 이어 준다',['직전 asked 기록 확인','빠진 정보 모델 호출은 생략'],'분류가 chat 또는 unclear이고 직전에 빠진 정보를 물었다면 request로 바꾼다. status처럼 다른 일을 분명히 골랐다면 그 일을 따른다. 이미 물었으므로 check_missing은 다시 부르지 않는다. 비슷한 이슈는 지금 답만으로는 못 찾으므로 처음 요청 글을 함께 넣어 찾는다.',O,151,160),similarCode(),draft(),preview(),approval(),create(),answer(),show()],{result:'승인 후 새 이슈 1개 · 이 턴은 모델 3회',note:'이전에 질문한 턴의 모델 호출은 여기 횟수에 넣지 않았다. 처음 질문을 만들 때 2회, 지금 추가 답변을 처리할 때 이 경로는 3회다.'});
add('request-duplicate','request','이미 열린 비슷한 이슈가 있음','비슷한 이슈를 알리고 초안 카드까지 간다','@매니저 로그인 버튼 오류를 이슈로 남겨 주세요. PC에서 매번 생겨요.',[
human('정보가 충분한 요청을 보냈고 열린 비슷한 이슈가 있는 경우다.'),prep(),classify('request'),missing(),similarCode('비슷한 열린 이슈가 있는 경우'),draft(),preview(),approval(),create(),answer(),show()],{result:'승인 카드에 비슷한 항목이 함께 보임 · 승인하면 새 이슈, 거절하면 없음',note:'10/29 판 5: 같은 일인지 모델이 묻지 않는다. 임베딩 점수로도 같은 일을 가를 수 없었다(#151). 비슷한 이슈는 답과 승인 카드에 함께 보이고, 같은 일이면 사람이 카드에서 거절한다.'});

add('status-issue','status','이슈 진행 질문','진행 질문은 조회 결과를 받아 답한다','@매니저 쿠폰 버그는 지금 어디까지 됐어요?',[
...queryStart('진행 상황을 묻는 메시지를 보낸다.'),withRef(withRef(answer('조회한 상태를 설명한다','모델이 조회 결과의 번호·제목·상태·주소를 읽고 직군에 맞게 답한다. 담당·예정일은 조회 결과에 별도 칸으로 오지 않는다. 확인하지 못한 담당·일정은 만들지 않도록 지시받는다. 이 노드에는 팀 맥락의 구성원 목록을 넘기지 않는다. 일정을 물었는데 답에 날짜도 확인 필요도 없으면 코드가 «일정은 조회 결과에 나와 있지 않아 확인이 필요합니다» 한 줄을 붙인다. 한 턴에 같은 조회(같은 도구·같은 인자)를 다시 부르면 코드가 실행하지 않고 앞 결과로 답하라고 돌려준다.'),O,232,237),O,437,443),show()],{result:'조회 결과와 채팅 답변 · 외부 변경 없음',note:'조회 도구는 승인 없이 실행한다. 이슈 목록(list_tasks)을 고르거나 검색 낱말을 바꿔 재검색하면 실제 호출 횟수는 달라질 수 있다.'});
add('status-pr','status','PR·리뷰 대기 질문','PR 목록을 조회하고 그 상태를 설명한다','@매니저 지금 리뷰 대기 중인 PR이 뭐예요?',[
human('PR 또는 리뷰 대기를 묻는다.'),prep(),classify('status'),step('ai','열린 PR 목록을 요청한다',['list_pulls 호출 요청','이슈 목록과 구분해서 선택'],'진행 답변 노드는 PR·리뷰 대기를 물으면 열린 PR 목록 도구를 쓰라고 지시한다.','host/prompts/nodes/status/prompt.md',1,11),step('code','열린 PR을 조회한다',['초안이면 작성 중','그 외 열린 PR은 리뷰 대기'],'GET /pulls?state=open으로 읽는다. draft 여부로 상태 이름을 붙이는 단순 구분이다. 실제 리뷰 승인 여부·검토 요청자까지 조회하는 도구는 아니다.',G,113,117,{toolExec:true}),answer('번호와 상태를 읽고 답한다','개발자는 번호·제목·상태·링크로, 비개발자는 일 — 상태 형태로 한 줄씩 답하도록 지시받는다. 조회 표의 상태 낱말을 그대로 옮기고, 담당·날짜가 없으면 확인 필요라고 쓴다. 도구가 리뷰 대기라고 이름 붙인 결과만으로 실제 검토 상태를 더 추측해서는 안 된다.'),show()],{result:'열린 PR 목록과 설명 · PR 생성·수정 없음',note:'현재 list_pulls가 붙이는 ‘리뷰 대기’는 초안이 아닌 열린 PR이라는 뜻이다. 실제 리뷰가 끝났는지까지 확인한 결과는 아니다.'});

add('change','change','기술 설명·결정 변경','관련 결정을 찾고 이유와 선택지를 설명한다','@매니저 쿠폰을 한 장만 쓰게 정한 이유가 뭐예요? 여러 장 쓰게 바꾸면 안 되나요?',[
...queryStart('결정 변경이나 기술 설명을 쉽게 풀어 달라는 부탁을 보낸다.','change'),answer('찾은 근거로 이유와 선택지를 쓴다','change 노드는 관련 이슈·결정을 찾고 정한 이유, 바꾸면 생길 영향, 선택지를 쉬운 말로 설명하도록 지시한다. 조회되지 않은 일정·영향은 쓰지 않는다. 담당·일정은 조회 결과에 있을 때만 쓰고 없으면 담당 확인 필요라고 쓴다. 이 노드에는 팀 맥락의 구성원 목록을 넘기지 않아 조회 결과에 없는 담당 이름을 짐작하지 않게 한다. 개발자에게는 찾은 이슈 번호를 적고, 비개발자에게는 개발 용어를 바꿔 쓴다. 이 노드에는 이슈 생성 도구가 없다.'),show()],{result:'설명과 선택지만 남음 · 이슈 생성 없음',note:'분류 지시문은 ‘캐시 무효화가 뭐예요?’ 같은 기술 설명도 change로 보낸다. 실제 노드 지시문은 결정 변경을 중심으로 쓰여 있다.'});

add('report','report','진행 보고 보내기','쉬운 말 보고를 승인받아 팀에 전송한다','@매니저 로그인 수정 PR을 올렸어요. 아직 리뷰 전이에요. 기획 쪽에 진행 보고를 보내 주세요.',[
human('개발자가 확인된 진행 내용과 보고 요청을 보낸다.'),prep(),classify('report'),step('ai','보고할 글과 도구 인자를 쓴다',['plain: 쉬운 말 보고','detail: 개발 메모 · ref: 관련 항목'],'모델이 send_progress_report의 plain·detail·ref를 채운다. 별도 번역 모델을 부르지 않는다. 대화에 없는 날짜·담당·영향은 만들지 않도록 지시한다.',T,298,305),step('code','본문과 전송 위치를 미리 보여 준다',['#진행에 갈 쉬운 말','팀 도구별 새 항목 / 댓글'],'구성원들이 고른 도구·대상을 모으고 같은 곳은 한 번만 남긴다. ref가 있고 요청자와 같은 도구·대상일 때만 댓글, 다른 대상에는 새 항목을 만든다.',T,264,295),approval(),step('code','팀원들의 작업 도구에 쓴다',['같은 도구·대상은 한 번','GitHub: 새 이슈 또는 댓글'],'승인 후 각 대상에 쉬운 말 보고와 개발 메모를 함께 남긴다. 대상별 실패는 결과에 기록하고 다른 대상 처리를 이어 간다.',T,306,322,{toolExec:true,write:true}),step('code','#진행에 글을 쓰고 결과를 저장한다',['채널에는 plain만 남김','성공·실패 표를 모델에 전달'],'외부 도구 처리를 마친 다음 앱의 #진행 채널에 쉬운 말 보고를 남긴다. 채널이 없으면 만든다. 서버는 도구 결과를 대화에 저장한다.',T,323,328),answer('어디에 보냈는지 알린다','결과 표를 읽고 남긴 곳과 남기지 못한 곳을 설명한다. 도구 결과가 표에서 일부 실패를 말하면 그 사실을 그대로 전달해야 한다.'),show()],{result:'#진행 채널 글 + 팀 작업 도구의 이슈·댓글',note:'순서는 외부 작업 도구 → #진행 채널이다. 일부 대상에 실패해도 이미 남긴 보고는 남는다. 화면의 거절 경로를 고르면 두 곳 모두 쓰기 전에 멈춘다.'});

const audioHuman=()=>step('human','회의 녹음을 첨부한다',['@매니저 회의 정리해 줘','녹음 파일과 함께 전송'],'팀 채팅에서는 녹음도 @매니저와 함께 보낸다. 녹음이 있으면 의도 분류 모델을 부르지 않고 meeting 노드로 간다.',O,90,109);
const audioPrep=()=>step('code','녹음을 올리고 조각으로 나눈다',['화자 구분은 가능할 때 실행','화자 경계 또는 쉼에서 자름'],'앱이 녹음을 올린다. 코드는 음성을 짧은 조각으로 나눈다. 화자 구분이 없거나 실패하면 쉼을 기준으로 최대 약 30초씩 나눈다. 화자 구분 자체도 설정된 음성 모델을 쓰는 별도 처리다.',ST,148,198);
const stt=()=>step('ai','음성을 글로 받아쓴다',['Whisper 계열 STT 호출','잘린 조각마다 받아쓰기'],'소리를 글로 옮기는 모델(STT)을 조각마다 부른다. 대화 모델 호출 횟수와 따로 센다. 일부 조각 실패는 확인 필요로 남긴다. 전체 실패나 서버 연결 불가는 오류다.',ST,243,264,{llm:0,speech:true});
const transcript=()=>step('code','받아쓴 글을 저장한다',['녹음 시각·화자 표기 포함','이번 녹음만 모델에 전달'],'받아쓴 글은 대화에 저장한다. 녹음은 삭제를 시도한다. 회의 정리 모델에는 이번 녹음 내용만 보내며 같은 방의 이전 회의 대화를 섞지 않는다. 녹음은 분류를 생략한다.',O,104,141);
const meetingDraft=()=>step('ai','회의록과 할 일을 정해진 칸에 넣는다',['draft_minutes 호출 요청','결정·보류·할 일·질문과 근거'],'모델이 제목·배경·화자와 항목별 종류·내용·담당·기한·근거 문장·시각을 JSON으로 채운다. JSON은 이름 붙은 칸으로 값을 보내는 형식이다. 저장 코드를 직접 실행하지 않는다.',T,234,242);
const meetingCheck=()=>step('code','내용을 검사하고 카드를 만든다',['근거·이름·중복·담당 확인','회의록과 할 일 한 장에 표시'],'minutes.py가 근거 문장·이름·직무·시각을 확인하고 담당과 업무별 묶음을 만든다. 근거 없는 항목은 확인 필요라고 표시하며 모두 막지는 않는다. 칸 형식이 틀리면 승인 전에 오류를 모델에 돌려준다.',T,208,231);
const minutesWrite=()=>step('code','회의록 이슈 하나를 만든다',['제목에 [회의록]을 붙임','회의록 라벨을 요청'],'승인 후 draft_minutes는 build를 다시 거쳐 요청자의 작업 도구에 회의록을 먼저 만든다. GitHub라면 이슈다. 라벨을 붙이지 못해 422가 오면 라벨 없이 저장한다.',T,243,249,{toolExec:true,write:true});
const tasksWrite=()=>step('code','할 일마다 이슈를 만든다',['같은 요청자의 저장소에 생성','담당·기한·회의록 번호는 본문'],'각 할 일을 이슈로 만들고 본문에 담당·기한·근거·회의록 번호를 넣는다. GitHub 담당자 칸은 지정하지 않는다. 일부 실패하면 성공한 항목은 남기고 실패한 것만 따로 알려 준다.',T,249,261);
add('meeting-audio','meeting','녹음 → 회의록·할 일','녹음 한 개가 회의록과 할 일 이슈가 된다','@매니저 회의 정리해 줘 + 녹음 첨부',[
audioHuman(),audioPrep(),stt(),transcript(),meetingDraft(),meetingCheck(),approval('회의록·할 일 목록·코드가 고친 내용을 한 승인 카드에서 확인한다. 여기서는 승인한 경우다.'),minutesWrite(),tasksWrite(),answer('저장한 회의록과 할 일을 알린다'),show()],{result:'회의록 이슈 1개 + 할 일별 이슈 · 담당은 본문에 기록',note:'대화 모델은 이 정상 경로에서 2회다. STT는 녹음 조각마다, 화자 구분은 설정돼 있을 때 별도로 동작한다. 할 일 이슈가 많아도 생성 루프 안에서 대화 모델을 매번 부르지는 않는다.'});
add('meeting-fail','meeting','받아쓰기 전체 실패','받아쓰기를 끝내지 못하면 회의 정리 전에 멈춘다','@매니저 회의 정리해 줘 + 녹음 첨부',[
audioHuman(),audioPrep(),step('ai','받아쓰기를 시도하지만 실패한다',['STT 서버 연결 불가','또는 모든 조각이 실패'],'일부 조각 실패와 다르다. 서버가 꺼졌거나 모든 조각을 받아쓰지 못한 경우에는 오류를 올린다. 대화 모델 호출은 하지 않는다.',ST,243,264,{llm:0,speech:true}),step('code','오류를 기록하고 처리를 끝낸다',['회의 정리 모델을 부르지 않음','녹음 삭제를 시도'],'오류를 앱에 보내고 done으로 끝낸다. 회의록·할 일 생성과 승인 카드까지 가지 않는다.',O,129,141),show('앱에 실패 이유가 보인다','회의록은 만들지 않았다. 재전송 여부는 사람이 결정한다. 일부 조각만 실패했다면 실패한 구간을 확인 필요로 남기고 정상 회의 정리를 계속한다.')],{result:'실패 안내만 남음 · 대화 모델 0회',note:'‘일부 조각 실패’는 이 종료 경로가 아니다. 일부만 실패했다면 확인 필요 표시가 있는 받아쓴 글로 회의 정리를 이어 간다.'});
add('meeting-repair','meeting','회의록 형식을 한 번 수정','칸 모양이 틀리면 오류를 읽고 다시 작성한다','@매니저 회의 정리해 줘 + 녹음 첨부',[
audioHuman(),audioPrep(),stt(),transcript(),meetingDraft(),step('code','형식 오류를 모델에 돌려준다',['items·kind·내용 등의 형식 검사','아직 승인·저장은 하지 않음'],'_built에서 형식 검사를 통과하지 못하면 오류와 고쳐서 다시 부르라는 안내를 도구 결과로 돌려준다. 모델이 이 결과를 받으려면 다음 모델 호출이 필요하다.',T,208,223),step('ai','오류를 읽고 다시 요청한다',['JSON의 잘못된 칸을 수정','draft_minutes를 다시 호출'],'같은 노드 지시문·대화 기록에 형식 오류 결과가 붙는다. 모델이 틀린 칸을 수정해 다시 도구를 요청한 예다. 이 단계도 대화 모델 1회다.',O,195,231),meetingCheck(),approval(),minutesWrite(),tasksWrite(),answer(),show()],{result:'형식 수정 후 승인 → 회의록·할 일 저장',note:'이 경로는 처음 초안 1회 + 수정 1회 + 저장 결과 답변 1회로 대화 모델 3회다. 두 번 틀렸을 때의 대체 경로는 다음 탭에 따로 있다.'});
add('meeting-fallback','meeting','두 번 실패 → 글 회의록','두 번 형식이 틀리면 글 회의록과 할 일을 따로 만든다','회의 녹음의 초안 형식이 두 번 틀린 경우',[
audioHuman(),audioPrep(),stt(),step('ai','첫 회의록 초안을 요청한다',['draft_minutes 인자를 작성','형식이 틀린 경우'],'받아쓴 글을 바탕으로 모델이 구조화된 초안을 만들었지만 칸 형식이 틀렸다고 가정한 경로다.',T,234,242),step('code','첫 오류를 돌려준다',['draft_failures = 1','고쳐서 다시 부르라고 안내'],'아직 승인 카드나 외부 이슈가 생기지 않았다.',T,215,223),step('ai','초안을 고쳐 다시 요청한다',['두 번째 draft_minutes','이번에도 형식이 틀린 경우'],'오류를 읽고 다시 작성했으나 두 번째 형식 검사도 실패한 예다.',O,195,231),step('code','다른 저장 방법을 안내한다',['draft_failures = 2','save_minutes와 create_task 안내'],'코드가 글 회의록은 save_minutes로, 할 일은 create_task로 만들라고 오류 결과에 적는다. 자동으로 도구를 바꿔 실행하는 것은 아니다.',T,219,223),step('ai','글 회의록 저장을 요청한다',['save_minutes 호출 요청','회의록 본문을 글로 작성'],'모델이 오류 안내를 따르고 글 회의록을 먼저 저장하도록 요청한 예다.',T,193,201),approval(),step('code','글 회의록 이슈를 만든다',['[회의록] 제목과 본문','반환된 회의록 번호 저장'],'save_minutes는 회의록 이슈만 만든다. 할 일 이슈는 별도 도구가 필요하다.',T,193,205,{toolExec:true,write:true}),step('ai','할 일 하나의 생성을 요청한다',['create_task 호출 요청','회의록 번호를 본문에 넣음'],'저장 결과를 읽고 할 일 하나를 생성하도록 요청한 경로다. 여러 할 일을 같은 모델 응답에서 요청할 수도 있다.',T,118,129),approval('할 일 생성은 별도 쓰기 도구여서 별도 승인 카드가 뜬다. 이 그림은 할 일 한 개를 만드는 경우다.'),create(),answer(),show()],{result:'회의록 이슈 1개 + 할 일 이슈 1개 · 승인 2번',note:'모델이 안내에 따라 도구를 바꾸고 할 일 한 개를 따로 요청한 예다. 이 경로의 대화 모델 호출은 5회다. 할 일이 여러 개면 도구 수와 승인 수가 늘 수 있다.'});
add('meeting-memo','meeting','글 메모 → 먼저 확인 질문','글 메모는 먼저 정리해 보여 주고 저장할지 묻는다','@매니저 오늘 메모 정리해 줘. 로그인 오류는 현우가 확인하고, 새 화면 시안은 다음 회의에서 보자고 했어요.',[
human('녹음 없이 글 메모를 보낸다.'),prep(),classify('meeting'),withRef(step('ai','메모를 정리하고 저장할지 묻는다',['결정·보류·할 일·질문 정리','이슈로 남길지 확인 질문'],'글로 붙인 메모는 먼저 정리해 보여 주고 할 일을 이슈로 남길지 묻도록 지시한다. 처음 받은 턴에는 코드가 저장 도구(draft_minutes·save_minutes·create_task)를 빼고, 회의록 칸 이름 없이 사람이 읽는 목록으로 쓰라는 줄을 지시문 끝에 붙인다. 그래서 이 턴에는 저장할 수 없다.','host/prompts/nodes/meeting/prompt.md',17,18),O,202,206),show('정리한 메모와 질문이 보인다','사람이 다음 메시지로 저장 요청을 보내면 다시 분류·노드 처리를 시작한다. 저장 도구를 요청하면 승인 카드도 거친다.')],{result:'정리한 글과 저장 여부 질문 · 외부 생성 없음',next:'meeting-memo-save',note:'글로 “남겨 주세요”라고 답하는 것과 승인 카드에서 저장을 승인하는 것은 서로 다른 단계다.'});
add('meeting-memo-save','meeting','글 메모 → 저장 요청 후','앞서 올린 메모를 다시 모아 회의록과 할 일을 만든다','@매니저 위 회의 메모로 회의록과 할 일을 이슈로 남겨 주세요.',[
human('앞선 글 메모를 회의록·이슈로 저장해 달라고 명확히 요청한다.'),step('code','메시지와 맥락을 준비한다',['대화에 메시지 저장','직군·프로젝트·채널 확인'],'서버가 이번 메시지를 대화에 저장하고 프로젝트·직군·채널 정보를 준비한다.',O,110,124),step('code','앞선 회의 자료를 모은다',['최근 녹음의 받아쓴 글 우선','없으면 최근 사람 말 6개'],'_meeting_material이 회의 도구의 검사용 원문을 만든다. 이 준비는 분류 전에 한다. 모델에는 대화 기록도 함께 전달되며, 회의 도구는 이 원문을 기준으로 근거를 확인한다.',O,265,277),step('code','관련 항목을 미리 찾는다',['이슈가 있는 작업 도구에서 조회','일 종류 분류의 참고로 전달'],'원문을 준비한 다음 관련 항목을 찾아 분류에 함께 넣는다. 조회 실패는 빈 목록으로 처리하며 분류는 계속한다.',O,147,150),classify('meeting'),meetingDraft(),meetingCheck(),approval(),minutesWrite(),tasksWrite(),answer(),show()],{result:'승인 후 회의록 1개와 할 일별 이슈',note:'회의 자료 준비는 실제 코드에서 노드 분류 전에 이뤄진다. 글 메모의 날짜·담당·기한도 원문에서 확인할 수 있는 것만 써야 한다.'});

const fileClass=example=>[human(example),prep(true),classify('files')];
add('files-name','files','파일 이름으로 찾기','파일을 찾고 결과를 읽어 답한다','@매니저 내 PC에서 지난주 회의 파일을 찾아 주세요.',[
...fileClass('파일 이름·폴더·날짜 조건으로 찾는 요청을 보낸다.'),step('ai','파일 검색 조건을 작성한다',['find_files 호출 요청','이름·기간·종류 조건'],'files 노드에서 허용한 fileflow 도구 중 find_files를 선택하고 검색 조건을 만든다.',FF,64,73),step('code','설정한 폴더에서 파일을 찾는다',['처음에는 폴더를 스캔','이름·날짜 등으로 결과를 거름'],'설정한 루트 폴더만 스캔하고 이름·종류·수정 시각·크기 조건으로 거른다. 위치·수정일·크기 등의 표를 돌려준다. 파일을 옮기지는 않는다.',FF,52,88,{toolExec:true}),answer('찾은 파일과 위치를 알려 준다'),show()],{result:'파일 경로와 검색 결과 · 파일 이동 없음',note:'조회에는 승인 카드가 없다. 프로젝트와 분리한 내 PC 서버를 쓸 때는 개인 대화에서 실행한다. 서버에 파일 도구와 폴더 설정이 있어야 한다.'});
add('files-content','files','내용 검색 → 색인 후 다시 찾기','내용을 미리 모으지 않았다면 승인 후 색인하고 다시 찾는다','@매니저 내 문서에서 쿠폰 회의 내용이 들어간 파일을 찾아 주세요.',[
...fileClass('파일 이름이 아니라 문서 안의 글로 찾으려는 요청이다.'),step('ai','내용 검색을 요청한다',['search_content 호출 요청','문서 안에서 찾을 낱말 작성'],'파일 내용 검색 도구를 요청한다. 아직 이 폴더의 내용을 색인하지 않아 결과가 없다고 가정한 경로다.',FF,229,236),step('code','검색 결과가 없다고 돌려준다',['기존 내용 색인에서 검색','색인이 없으면 먼저 만들라고 안내'],'검색용으로 미리 모은 글에서 찾는다. 없으면 결과 없음과 index_files 안내를 돌려준다.',FF,229,236,{toolExec:true}),step('ai','내용 색인 생성을 요청한다',['index_files 호출 요청','대상 폴더를 지정'],'모델이 검색 결과 안내를 읽고 대상 폴더를 색인하도록 요청한 예다.',FF,216,225),step('code','대상·개수·예상을 미리 보여 준다',['새 파일·변경 파일 확인','내용 색인 승인 카드'],'코드가 대상 폴더를 검사하고 처리할 파일 수와 예상 소요를 미리 보여 준다.',FF,198,213),approval(),step('code','파일에서 글을 뽑아 저장한다',['문서·PDF·이미지 글자 추출','내 PC 내용 검색 색인 갱신'],'승인 후 색인을 만든다. 이미지·스캔 PDF의 글자는 OCR로 읽는다. 파일을 옮기는 작업은 아니다.',FF,216,225,{toolExec:true,write:true}),step('ai','내용 검색을 다시 요청한다',['완료 결과를 받은 뒤 재호출','search_content 다시 요청'],'색인 결과를 읽고 다시 검색하도록 도구를 요청한 예다.',FF,229,236),step('code','낱말이 든 문서 내용을 찾는다',['위치·일치 부분·경로 반환','조회에는 승인 없음'],'모은 내용에서 낱말이 모두 들어간 곳을 찾고 일치 부분과 파일 경로를 돌려준다.',FF,229,236,{toolExec:true}),answer(),show()],{result:'내용 색인 갱신 + 파일 내용 검색 결과',note:'이미 색인돼 있으면 처음 검색 결과에서 바로 답할 수 있다. 이 그림은 첫 검색 실패 → 색인 → 재검색 경로이며 모델 5회다.'});
add('files-move','files','폴더 정리·이동','이동 계획을 만든 뒤 사람의 승인을 받고 옮긴다','@매니저 다운로드 폴더를 종류별로 정리해 주세요.',[
...fileClass('설정한 폴더 안의 파일을 종류별로 옮겨 달라고 요청한다.'),step('ai','정리 계획을 요청한다',['plan_organize 호출 요청','정리할 폴더 지정'],'모델이 실제 이동 전에 정리 계획 도구를 요청한다.',FF,91,111),step('code','파일별 이동 계획을 만든다',['종류별 폴더·이름 변경 확인','계획 ID와 표 반환'],'폴더를 스캔하고 이동할 위치·이름 충돌·옮길 수 없는 항목을 계획한다. 계획만 만들며 아직 파일을 이동하지 않는다.',FF,91,111,{toolExec:true}),step('ai','계획을 읽고 실행을 요청한다',['apply_plan 호출 요청','계획 ID·제외할 파일 지정'],'모델이 반환된 계획 ID를 사용해 적용 도구를 요청한다. 어떤 항목을 제외할지도 인자에 넣을 수 있다.',FF,146,161),step('code','이동할 파일을 카드로 보여 준다',['이동·이름 변경·제외 항목','파일별 이동 계획 표 표시'],'계획 ID를 조회하고 제외할 파일을 뺀 뒤 실제 옮길 파일과 이름이 바뀔 개수를 계산한다. 승인 카드에 파일별 이동 계획을 보여 준다. 아직 파일을 옮기지 않는다.',FF,146,152),approval(),step('code','파일을 실제로 옮긴다',['이동·이름 변경 수행','되돌리기 기록과 결과 저장'],'승인 후 mover.apply_plan을 실행한다. 같은 계획을 두 번 실행하지 못하게 먼저 꺼내며, 이동 기록을 남기고 검색 캐시를 지운다.',FF,155,167,{toolExec:true,write:true}),answer('옮김·건너뜀·실패를 알린다'),show()],{result:'내 PC 파일 이동 + 되돌리기 기록',note:'모델은 이동할 파일을 직접 조작하지 않는다. 코드가 계획하고 이동하며, 사람은 적용 직전 미리보기에서 승인한다.'});
add('files-undo','files','최근 정리 되돌리기','최근 이동 기록을 확인하고 승인 후 되돌린다','@매니저 방금 파일 정리한 것을 되돌려 주세요.',[
...fileClass('가장 최근 파일 정리를 되돌려 달라고 요청한다.'),step('ai','되돌리기 도구를 요청한다',['undo_last 호출 요청','최근 정리 기록을 사용'],'모델이 files 노드에서 되돌리기 도구를 선택한다.',FF,177,191),step('code','되돌릴 이동 기록을 보여 준다',['최근 이동한 파일·현재 위치','돌아갈 원래 위치 표시'],'최근 정리 기록을 읽고 승인 카드에 현재 위치와 원래 위치를 보여 준다.',FF,177,181),approval(),step('code','기록대로 원래 위치로 되돌린다',['undo_batch 실행','복구·건너뜀·실패 결과 저장'],'승인 후 가장 최근 이동 묶음을 되돌리고 검색 캐시를 지운다. 되돌릴 기록이 없거나 실행할 수 없으면 도구 오류로 돌려준다.',FF,185,191,{toolExec:true,write:true}),answer(),show()],{result:'되돌린 파일과 복구 결과 · GitHub 변경 없음'});

for(const [id,label,example,title,body] of [
['chat','일반 대화','@매니저 버그를 어떻게 전달하면 좋을까요?','짧게 안내 문장을 쓴다','인사·사용법·방법을 묻는 조언은 chat으로 분류한다. 외부 작업 도구 목록이 비어 있으므로 모델이 글로 답하고 끝낸다.'],
['out_of_scope','범위 안내','@매니저 개인 메일을 대신 써 주세요.','범위와 가능한 일을 안내한다','팀 협업 범위 밖 요청은 할 수 없다고 한 문장으로 알리고 가능한 일을 짧게 안내하도록 지시한다. 대신 메일을 써 주거나 외부 도구를 실행하지 않는다.'],
['unclear','원하는 일 되묻기','@매니저 이거 좀 봐 주세요.','원하는 일을 한 문장으로 묻는다','원하는 일을 알 수 없거나 분류 형식이 깨졌거나 유효한 확신도가 낮으면 unclear로 간다. 도구 없이 모델이 한 문장으로 원하는 일을 묻는다. 요청 정리의 고정 질문과 다른 경로다. 첨부 없이 «이거 좀 봐 주세요»처럼 가리키는 말과 부탁만 있으면 분류와 상관없이 코드가 이 경로로 보낸다.']]){
add(id,id,label,label+'는 외부 작업 없이 답하고 끝난다',example,[human(example),prep(),classify(id),step('ai',title,['허용 작업 도구 없음','노드 지시문으로 답변 작성'],body,'host/prompts/nodes/'+id+'/prompt.md',1,{chat:7,out_of_scope:8,unclear:7}[id]),show(id==='unclear'?'질문을 보낸 뒤 답을 기다린다':'채팅 답변을 보여 주고 끝낸다',id==='unclear'?'사람이 다음 말을 보내면 다시 접수·분류한다. 이 경로의 질문은 check_missing의 고정 질문과 다르다.':'외부 항목을 생성하거나 전송하지 않는다.')],{result:'채팅 답만 남음 · 모델 2회 · 승인 없음'});
}
add('quiet','common','@매니저를 부르지 않은 팀 대화','매니저를 부르지 않으면 AI 없이 저장한다','팀원끼리 오늘 오후에 확인할게요, 라고 대화한 경우',[
human('팀 채팅에 @매니저 없이 말을 보낸다.'),step('code','팀 채팅의 호출 여부를 본다',['team 대화 + @매니저 없음','매니저 처리로 보내지 않음'],'이 조건은 팀 채팅에 적용된다. 개인 대화나 일반 채널에 똑같이 적용되는 조건은 아니다.',A,361,373),step('code','사람 말을 저장하고 끝낸다',['대화 DB에 메시지 저장','모델·도구·승인 호출 없음'],'서버가 사용자 메시지만 저장하고 done 이벤트를 보낸다. 오케스트레이터의 run_turn은 실행하지 않는다.',A,361,384),show('팀원이 보낸 말만 보인다','AI의 답변은 생기지 않는다. 녹음을 보내려면 팀 채팅에서 @매니저와 함께 보내야 한다.')],{result:'팀 채팅 메시지만 저장 · 대화 모델 0회'});

const order=[['request','접수 담당 · 버그·기능·디자인','request'],['change','통역 담당 · 기술 설명·결정 변경','change'],['meeting','회의 서기 · 회의 정리','meeting'],['status','보고 담당 · 진행·PR 질문','status'],['report','보고 담당 · 진행 보고 보내기','report'],['chat','창구 · 일반 대화','chat'],['out_of_scope','창구 · 범위 안내','out_of_scope'],['unclear','창구 · 원하는 일 되묻기','unclear'],['files','직원 밖 · 내 PC 파일 작업','files'],['common','매니저 호출 없음','접수']];
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
// feat/role-output-quality의 이슈 칸 작성·직군별 조회 표·보고 검사에 맞춘 설명.
const PW='host/agent_host/plainwords.py';
for(const sc of scenes){for(const s of sc.steps){if(s.title==='접수하고 관련 항목을 찾는다'){s.detail+=' 관련 항목은 본문 앞부분도 분류 입력에 넣는다.';s.refs.push(source(F,239,250));}if(s.title==='GitHub에서 낱말로 찾는다'){s.lines=['최근 이슈·PR 최대 100개','번호·상태·본문 앞부분 반환'];s.detail='제목·본문의 낱말을 대조해 찾는다. 번호·제목·상태·주소와 본문 앞부분(최대 160자와 생략 표시)을 도구 결과에 넣는다. 비개발자 표에는 쉬운 상태만 넣고, 개발자 표에는 원래 상태와 쉬운 말을 함께 넣는다. 조회에는 승인이 없다.';s.refs.push(source(G,329,345),source(T,84,99));}}}
const tableForReader=()=>step('code','직군에 맞는 조회 표를 만든다',['비개발자: 쉬운 상태만 전달','개발자: 원래 상태 + 쉬운 말'],'조회 도구 안의 _rows가 계정 직군에 따라 표를 만든다. 비개발자는 일·상태·번호·주소를 받고 상태에는 plain_state가 고른 쉬운 말만 들어간다. 개발자는 번호·제목·원래 상태와 쉬운 말 칸을 함께 받는다. 검색 결과이면 본문 앞부분도 덧붙인다. 비개발자에게 주는 본문 앞부분에서는 total() 같은 코드 이름이 든 조각을 뺀다. 제목·본문 전체를 다시 쓰거나 별도 모델을 부르는 처리는 아니다.',null,0,0,{refs:[source(T,41,48),source(PW,33,37)]});
for(const id of ['status-issue','status-pr']){const sc=scenes.find(s=>s.id===id);const i=sc.steps.findIndex(s=>s.toolExec);sc.steps.splice(i+1,0,tableForReader());}
const report=scenes.find(s=>s.id==='report');const rp=report.steps.find(s=>s.title==='본문과 전송 위치를 미리 보여 준다');rp.title='보낼 말과 전송 위치를 검사한다';rp.lines=['지정된 개발 용어가 남았나 검사','통과하면 본문·대상 미리보기'];rp.detail+=' 승인 카드를 만들기 전에 _check_plain이 plain에 지정된 개발 용어나 total() 같은 함수 표현이 있는지 검사한다. 발견하면 오류를 모델에 돌려줘 고치게 하며, 이때 전송은 하지 않는다.';rp.refs.push(source(T,280,295));
const rsteps=report.steps.map(s=>({...s}));rsteps[3]={...rsteps[3],title:'쉬운 말 칸에 개발 용어를 남긴다',lines:['plain에 PR·머지 등이 남음','아직 도구 실행 전인 초안']};rsteps.splice(4,0,step('code','개발 용어를 찾아 돌려보낸다',['승인 카드 전에 검사 실패','모델에 쉬운 말 재작성 요청'],'_check_plain이 지정된 용어나 함수 표현을 발견하면 ToolError를 돌려준다. 사람에게 승인 카드를 띄우거나 보고를 전송하기 전이다.',null,0,0,{refs:[source(T,280,295),source(PW,21,51)]}),step('ai','오류를 읽고 쉬운 말로 고친다',['plain에서 개발 용어를 풀어 씀','진행 보고 도구를 다시 요청'],'오류 안내를 받은 모델이 plain은 쉬운 말로 바꾸고 기술 용어·번호는 필요한 경우 detail에 둔다. 이 재작성도 대화 모델 호출 한 번이다.',O,195,231));
scenes.splice(scenes.indexOf(report)+1,0,{id:'report-rewrite',group:'report',label:'개발 용어 발견 → 다시 작성',title:'보고에 개발 용어가 남으면 승인 전에 다시 쓴다',example:'진행 보고 초안의 쉬운 말 칸에 PR·머지 같은 용어가 남은 경우',steps:rsteps,result:'검사를 통과한 보고를 승인 후 전송',note:'현재 코드는 지정된 용어와 함수 표현을 검사한다. 모든 전문 용어·환각·누락을 검사하는 기능은 아니다. 이 예시는 최초 작성·재작성·분류·결과 답변으로 대화 모델 4회다.'});
const cite=(file,a,b=a)=>{const id=source(file,a,b),e=evidence[id];return `<button class="source-button" data-source="${esc(id)}">${esc(file)}:${e.start}–${e.end}</button>`;};
legacy.roles=`<section id="roles"><h2>직군은 지시문과 조회 표를 바꾼다</h2><p>로그인한 계정의 role이 dev 또는 non_dev 프리셋을 고른다. 개발자는 개발 용어와 번호·경로, 비개발자는 쉬운 말과 확인된 일정·담당·영향을 중심으로 설명하게 한다.</p><p>${cite(C,166,171)} · ${cite('host/prompts/presets/dev.yaml',1,7)} · ${cite('host/prompts/presets/non_dev.yaml',1,9)}</p><p>조회 도구의 _rows가 직군별 표를 만든다. 비개발자는 일·상태·번호·주소를 받고, 원래 상태 대신 plain_state로 정한 쉬운 상태만 받는다. 개발자는 원래 상태와 쉬운 말을 함께 받는다. 제목·본문의 모든 용어를 코드가 바꾸는 것은 아니다.</p><p>${cite(T,41,48)}</p><p>진행 답변은 개발자에게 번호·제목·상태·링크를, 비개발자에게 일 — 상태를 적도록 지시한다. 담당·날짜는 조회에서 확인된 경우만 쓰고 없으면 확인 필요라고 쓴다.</p><p>${cite('host/prompts/nodes/status/prompt.md',1,11)}</p><p>팀에 보내는 보고의 plain은 두 직군 모두 지정된 개발 용어·함수 표현 검사를 거친다. 검사 오류는 승인 전에 모델에 돌려준다. 이는 전체 답변의 환각·누락을 검증하는 기능은 아니다.</p><p>${cite(PW,12,51)} · ${cite(T,280,307)}</p><p>도구 결과를 받은 뒤 같은 노드 지시문으로 모델을 다시 부른다. 별도 통역 모델이나 최종 다듬기 전용 프롬프트는 없다.</p><p>${cite(O,195,231)}</p></section>`;
legacy.claims=`<section id="claims"><h2>알고 있던 네 가지와 현재 코드</h2><article class="claim"><span class="verdict">다름</span><h3>관련 이슈·PR을 임베딩 모델과 벡터 DB로 찾는다</h3><p>기본은 최근 이슈·PR 최대 100개의 제목·본문에서 낱말을 대조한다. 본문 앞부분도 결과에 넣는다. 임베딩(KURE-v1)은 EMBED_BASE_URL 을 설정할 때만 뜻이 가까운 항목을 앞에 더하고(기본 꺼짐), 벡터 DB 는 없다.</p><p>${cite(G,119,140)} · ${cite(G,329,345)}</p></article><article class="claim"><span class="verdict">다름</span><h3>쉬운 말 통역은 환각·누락 때문에 중단됐다</h3><p>쉬운 말 지시문과 통역·보고 기능이 남아 있다. 현재는 직군별 조회 표 구성과 쉬운 상태 변환, 보고의 지정 용어 검사도 코드에 있다. 과거 중단 이력과 사유는 확인 못 함.</p><p>${cite('host/prompts/nodes/change/prompt.md',1,14)} · ${cite(PW,12,51)} · ${cite(T,280,307)}</p></article><article class="claim"><span class="verdict partial">일부만 맞음</span><h3>회의 결과를 팀별 이슈로 만들고 담당자에게 할당한다</h3><p>승인 후 회의록 하나와 할 일별 이슈를 요청자의 작업 도구에 만든다. 회의록의 할 일은 업무별로 묶고 담당을 본문에 적는다. GitHub 담당자 칸을 지정하거나 팀별 저장소로 나누지 않는다.</p><p>${cite(T,243,261)} · ${cite(M,171,215)} · ${cite(G,142,153)}</p></article><article class="claim"><span class="verdict">다름</span><h3>최종 응답을 다듬는 전용 프롬프트가 있다</h3><p>도구 결과를 받은 뒤 같은 노드 지시문으로 모델을 다시 부른다. 이때 답하거나 다음 도구를 요청한다. 최종 문장을 다듬기 위해 별도 프롬프트로 바꾸는 단계는 없다.</p><p>${cite(O,184,231)}</p></article></section>`;
legacy.limits=`<section id="limits"><h2>확인 범위</h2><p>이 HTML은 최종 대조 때 읽은 코드의 내용을 기준으로 그렸다. feat/role-output-quality의 이슈 칸 작성·직군별 조회 표·보고 실패 안내도 반영했다. 서비스 소스는 수정하지 않았다.</p><p>대화 LLM 모델명은 10/26 운영 기록(서버를 켤 때 준 LLM_MODEL 값)을 따랐다. 서버 .env 파일은 직접 보지 않았다. 확인 못 함: 모델이 매번 이 경로를 따르는지, 실제 응답의 정확도·누락·대기 시간. 입력 문장과 흐름은 코드·지시문에 따른 예이며 실제 모델 출력이 아니다.</p><p>받아쓰기와 OCR(이미지 글자 읽기)은 대화 모델과 다른 처리다. 대화 모델 횟수에 합치지 않았다. 그림의 도구 생성·발송을 실제 서비스에 실행하지 않았다.</p></section>`;
legacy.evidence='<section id="evidence"><h2>현재 코드 근거</h2><p>각 단계의 근거 버튼은 같은 HTML 안의 코드 원문을 연다. 아래에서도 파일명이나 내용으로 찾을 수 있다. 줄 번호와 코드 조각은 최종 대조 때 읽은 판을 기준으로 함께 갱신했다.</p>'+Object.values(evidence).map((e,i)=>`<details class="source" id="current-source-${i}"><summary>${esc(e.file)}:${e.start}–${e.end}</summary><pre><code>${esc(e.text)}</code></pre></details>`).join('')+'</section>';
const deny=step('code','거절 결과를 대화에 저장한다',['실제 도구 함수는 실행 안 함','denied 결과를 모델에 전달'],'승인 대기가 false로 끝나면 실제 실행 함수를 부르지 않는다. 사용자가 거절함이라는 도구 결과를 저장한 뒤 모델을 다시 부른다.',O,423,433);
const error=step('code','도구 오류를 결과로 돌려준다',['오류 내용과 실패 결과 저장','이 경로에서는 재시도하지 않음'],'도구 함수에서 발생한 ToolError나 예외는 실패 결과로 모델에 전달된다. 모델이 재시도할 수도 있지만, 이 화면은 실패를 설명하고 끝내는 경로다. 외부 쓰기 도중 실패했다면 일부 반영됐는지는 실제 도구 결과로 확인해야 한다.',O,435,449);
for(const sc of scenes){for(const s of sc.steps){if(s.title==='녹음을 올리고 조각으로 나눈다'){s.kind='ai';s.engine='speaker';s.llm=0;s.title='가능하면 화자를 구분한다';s.lines=['ONNX 화자 구분 · 선택 사항','없거나 실패하면 쉼에서 분할'];s.detail='코드가 녹음을 WAV로 준비한 뒤, 설정돼 있으면 sherpa-onnx로 화자 구분을 실행한다. 안에서는 pyannote 구간 분할 모델과 3dspeaker 목소리 특징 모델을 쓴다. 그 구간을 바탕으로 코드가 받아쓰기 조각을 나눈다. 꺼져 있거나 실패하면 쉼에서 나눈다.';s.refs.push(source('host/agent_host/diarize.py',24,25),source('host/agent_host/diarize.py',87,123));}if(s.speech){s.engine='stt';s.modelKey='stt';}if(s.title==='파일에서 글을 뽑아 저장한다'){s.modelKey='ocr';s.modelOptional=true;s.lines=['문서 글자·OCR 조건부 추출','내 PC 검색 색인 갱신'];s.refs.push(source('host/fileflow/ocr.py',21,65),source('host/fileflow/extract.py',34,80));}}}
for(const sc of scenes){for(const s of sc.steps){
 if(s.title==='검색 결과를 읽고 이슈 칸을 채운다')s.refs.push(source(T,135,144),source(T,164,181));
 if(s.title==='이슈 초안을 미리 보여 준다')s.refs.push(source(T,135,161),source('host/agent_host/issue_format.py',85,101));
 if(sc.group==='report'&&s.title==='보낼 말과 전송 위치를 검사한다'){s.detail+=' 댓글 대상 ref가 항목 번호 모양이 아니면 비워 새 항목으로 보낸다.';s.refs.push(source(T,316,325));}
 if(sc.group==='report'&&s.title==='실행 결과를 읽고 답한다'){s.detail+=' 한 곳이라도 남기지 못하면 도구 요약과 노드 지시문에 따라 실패한 곳을 먼저 알린다.';s.refs.push(source(T,390,398));}
}}
const imageSteps=scenes.find(s=>s.id==='request-new').steps.map(s=>({...s}));imageSteps[0]=step('human','캡처를 붙여 요청을 보낸다',['문제 설명과 이미지 첨부','로그인 오류를 이슈로 요청'],'기기·재현·빈도를 글로 설명하고 캡처도 함께 붙인 요청이다. 이 예시는 OCR 처리 뒤 요청 정보가 충분하다고 판단된 경우다.',C,431,468);imageSteps.splice(1,0,step('code','캡처를 복사해 읽을 준비를 한다',['내 PC 호스트가 이미지 준비','서버가 따로 있으면 내용 업로드'],'앱이 내 PC 호스트에 첨부 준비를 요청한다. 이미지를 복사하고 OCR 결과를 얻는다. 팀 서버가 따로 있으면 앱이 이미지 바이트와 읽은 글을 함께 올린다.',C,490,507),step('ai','이미지 속 글자를 읽는다',['PaddleOCR · 한국어','읽은 글을 LLM 입력에 추가'],'PaddleOCR가 이미지를 읽어 글자 문자열을 만든다. 대화 모델 호출과 다르다. 이 경로의 대화 모델은 이미지 픽셀을 직접 받지 않고 OCR로 읽은 글을 받는다.',null,0,0,{engine:'ocr',llm:0,refs:[source('host/fileflow/ocr.py',21,65),source('host/agent_host/attachments.py',137,160)]}));scenes.splice(1,0,{id:'request-image',group:'request',label:'캡처 포함 요청 · OCR',title:'캡처는 OCR로 읽은 뒤 LLM에 전달한다',example:'@매니저 PC 크롬에서 로그인 버튼을 누르면 매번 반응이 없어요. 캡처를 보고 버그로 남겨 주세요.',steps:imageSteps,result:'OCR 글을 참고한 새 이슈 1개 · 승인 후 생성',note:'이 경로는 OCR → 같은 LLM의 분류·정보 확인·도구 요청·결과 답변이다. 별도 Vision 서비스로 이미지 픽셀을 보내는 경로는 아니다.'});
const payload={reviewedDate:REVIEW_DATE,scenes,order,evidence,legacy,deny,error,denyAnswer:answer('거절한 사실을 설명한다','실제 실행 대신 거절 결과를 받는다. 여기서는 다른 도구를 요청하지 않고 사용자의 거절을 알린 뒤 끝내는 경로다.'),errorAnswer:answer('실패 이유를 설명한다','오류 결과를 읽고 무엇을 하지 못했는지 설명한다. 여기서는 추가 도구를 요청하지 않고 끝낸다. 실행됐는지 확인되지 않은 외부 변경을 성공이나 미실행으로 단정하지 않는다.'),end:show()};
require('./v7-card-data.cjs')(payload,SNAP,evidence,F);   // 단계 카드: 입력 · 결과 · 예시와 함수 이름 · 지시문 판
// 상황 → «지시문과 실제 답» 페이지(docs/flow/prompts)의 녹화 질문. 값은 그 페이지의 질문 ID(질문-직군), 직군마다 다르면 {dev, non_dev}
payload.recorded={'request-new':'P-request-1-non_dev','request-image':'S1-1-scenario','status-pr':{dev:'P-status-2-dev',non_dev:'P-status-2-non_dev'},change:'P-change-1-non_dev',report:'P-report-2-report','meeting-audio':'S2-audio-01-scenario','meeting-memo':'P-meeting-1-non_dev',chat:'P-chat-1-non_dev',out_of_scope:'P-scope-1-non_dev',unclear:'P-unclear-1-non_dev'};
payload.models={
 llm:{name:'대화 LLM',model:'Qwen3-VL-8B-Instruct AWQ 4비트 · 팀 서버 vLLM',state:'팀 서버 기본 · 최종 시연은 상용 API(gpt-5.6-luna)',where:'글의 분류·빠진 정보 확인·도구 요청·결과 답변',detail:'LLM은 말을 이해하고 생성하는 대규모 언어 모델이다. 호스트는 하나의 self.llm을 반복해 부른다. OPENAI_MODEL과 주소를 바꾸면 다른 OpenAI 호환 모델·API를 쓸 수 있다. 도구 요청 뒤 다시 호출해도 새 종류의 모델로 바뀌는 것은 아니다. 팀 서버는 llm 자리를 켤 때 LLM_MODEL=cyankiwi/Qwen3-VL-8B-Instruct-AWQ-4bit 로 띄운다(10/26 운영 기준, 루트 README 설정 예). compose 에 적힌 기본값 Qwen/Qwen3-8B 는 값을 주지 않았을 때만 쓴다. 최종 시연은 같은 자리에 상용 API(OpenAI gpt-5.6-luna, 추론 강도 none)를 넣는다(10/29 강사 피드백). host/.env 의 OPENAI_BASE_URL 을 비우면 OpenAI 로 간다. 흐름은 그대로이고 모델만 바뀐다. 이때 호출은 게이트웨이를 거치지 않으므로, CALL_LOG_URL 을 넣으면 호스트가 호출마다 기록을 게이트웨이 POST /log 로 보낸다(못 보내면 모아 두었다가 다시, uid 로 한 번만). 앱 설정에서 «처리 기록 보기»를 켜면 답마다 맡은 직원 · 단계 · 모델 호출 수 · 토큰이 대화에 보인다. 실제 호출을 녹화한 «지시문과 실제 답» 페이지는 이 모델로 녹화했다.',scene:'status-pr',refs:[source('host/agent_host/__main__.py',35,39),source('host/agent_host/llm.py',68,106),source('server/compose.yml',149,156),source('server/gateway/app.py',221,225),source('server/compose.yml',60,72),source('host/agent_host/call_log.py',223,232),source('server/gateway/app.py',269,281),source(O,92,110)]},
 speaker:{name:'화자 구분 AI',model:'pyannote + 3dspeaker · ONNX',state:'녹음 · 선택 사항',where:'받아쓰기 전에 누가 말한 구간인지 구분',detail:'sherpa-onnx는 실행 엔진이다. 안에서 pyannote 구간 분할 모델과 3dspeaker 목소리 특징 모델을 사용한다. DIARIZE=off, 모델·패키지 없음, 실행 실패 시에는 화자 구분 없이 쉼에서 잘라 받아쓴다. 이 음성 특징 임베딩은 GitHub 이슈 검색용 임베딩과 다른 용도다.',scene:'meeting-audio',refs:[source('host/agent_host/diarize.py',24,25),source('host/agent_host/diarize.py',87,123),source(ST,148,198)]},
 stt:{name:'받아쓰기 AI',model:'openai/whisper-large-v3-turbo · 기본값',state:'녹음 처리',where:'나눈 녹음 조각마다 소리를 글로 변환',detail:'Whisper 계열 STT를 /audio/transcriptions로 호출한다. 녹음을 나눈 조각마다 요청하므로 호출 수는 녹음에 따라 달라진다. STT 모델·주소도 환경 설정으로 바꿀 수 있다. 받아쓴 글을 만든 뒤 대화 LLM이 회의 내용을 정리한다.',scene:'meeting-audio',refs:[source(ST,215,240),source(ST,243,272),source('server/compose.yml',95,105)]},
 ocr:{name:'이미지 글자 읽기 AI',model:'PaddleOCR · 한국어',state:'캡처 / 이미지·스캔 PDF',where:'캡처 첨부 준비, 파일 내용 색인에서 글자 추출',detail:'내 PC 호스트가 PaddleOCR 엔진으로 이미지 속 글자를 읽는다. 일반 텍스트·오피스 파일과 글자가 있는 PDF는 파서로 읽을 수 있어 항상 OCR을 쓰는 것은 아니다. 코드 주석은 PP-OCRv5로 설명하지만 실제 설치 모델 파일은 확인하지 않았다.',scene:'request-image',refs:[source('host/fileflow/ocr.py',1,65),source('host/fileflow/extract.py',34,80),source('host/agent_host/attachments.py',118,160)]},
 vision:{name:'별도 Vision 서비스',model:'Qwen/Qwen3-VL-8B-Instruct · 기본값',state:'설정에 정의 · 평소 켜지 않음',where:'채팅은 llm 자리로 가고, 그 자리가 이미 VL 모델(AWQ 4비트)이다',detail:'서버 compose에 vision 서비스가 정의돼 있다. 하지만 호스트는 대화 llm 서비스로만 연결되며, 팀 서버는 그 llm 자리에 같은 계열의 VL 모델(4비트 양자화)을 올려 쓴다. GPU 여유가 적어 원본 VL 모델을 따로 올리는 이 서비스는 평소 켜지 않는다. 캡처는 이미지가 아니라 OCR 글자로 전달한다.',configuredOnly:true,refs:[source('server/compose.yml',74,83),source('server/compose.yml',149,151),source('host/agent_host/attachments.py',137,160)]},
 embed:{name:'글 검색용 임베딩 서비스',model:'nlpai-lab/KURE-v1 · 기본값',state:'설정하면 비슷한 이슈 찾기에 씀 · 기본 꺼짐',where:'관련 항목 · 승인 카드의 비슷한 항목(EMBED_BASE_URL 이 있을 때). 검색 도구는 낱말 비교',detail:'서버 compose에 embed 서비스가 정의돼 있다. 호스트에 EMBED_BASE_URL 을 넣으면 지금 말과 이슈 제목의 유사도가 0.70 이상인 이슈를 낱말 겹침 결과 앞에 더한다. 기본은 꺼져 있고, 10/29 측정에서 켠 판이 끈 판보다 나은 곳이 없었다(#151). 벡터 DB 는 쓰지 않는다.',configuredOnly:true,refs:[source('server/compose.yml',85,93),source(G,119,140)]}
};
payload.roleSources={login:source(C,166,171),dev:source('host/prompts/presets/dev.yaml',1,7),non_dev:source('host/prompts/presets/non_dev.yaml',1,9),context:source('host/agent_host/project.py',42,60),node:source(O,184,187),table:source(T,41,48),words:source(PW,12,51),report:source(T,280,307)};
payload.legacy.evidence='<section id="evidence"><h2>현재 코드 근거</h2><p>각 단계의 근거 버튼은 같은 HTML 안의 코드 원문을 연다. 줄 번호와 코드 조각은 최종 대조 때 읽은 판을 기준으로 함께 갱신했다.</p>'+Object.values(evidence).map((e,i)=>`<details class="source" id="current-source-${i}"><summary>${esc(e.file)}:${e.start}–${e.end}</summary><pre><code>${esc(e.text)}</code></pre></details>`).join('')+'</section>';
fs.writeFileSync(path.join(BUILD,'v2-flow-data.json'),JSON.stringify(payload,null,2),'utf8');

const CSS=fs.readFileSync(path.join(OUT,'..','shared','tokens.css'),'utf8')+'\n'+fs.readFileSync(path.join(BUILD,'v2-style.css'),'utf8')+'\n'+fs.readFileSync(path.join(BUILD,'v3-role-style.css'),'utf8')+'\n'+fs.readFileSync(path.join(BUILD,'v4-model-style.css'),'utf8')+'\n'+fs.readFileSync(path.join(BUILD,'v5-arch-style.css'),'utf8');
const clientJS=fs.readFileSync(path.join(BUILD,'v2-client.js'),'utf8');
const lastRender=clientJS.lastIndexOf('\nrender();');
const JS=clientJS.slice(0,lastRender)+'\n'+fs.readFileSync(path.join(BUILD,'v3-roles.js'),'utf8')+'\n'+fs.readFileSync(path.join(BUILD,'v4-models.js'),'utf8')+'\n'+fs.readFileSync(path.join(BUILD,'v5-arch.js'),'utf8')+'\nrender();';
const html=`<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>@매니저 — 요청별 전체 흐름</title><style>${CSS}
${fs.readFileSync(path.join(BUILD,'v7-card-style.css'),'utf8')}
${fs.readFileSync(path.join(BUILD,'v8-design-style.css'),'utf8')}</style></head><body>
<header class="top"><div class="brand">@매니저 <span>요청별 전체 흐름</span></div><nav aria-label="설명서 메뉴"><button data-page="flows" class="active">흐름 보기</button><button data-page="overview">전체 구조</button><button data-page="arch">앱 구조</button><button data-page="models">모델 지도</button><button data-page="roles">직군별 답변</button><button data-page="claims">알고 있던 내용 확인</button><button data-page="evidence">코드 근거</button></nav><label class="pick"><span>디자인</span><select id="design" aria-label="디자인 고르기"><option value="flow">흐름 지도</option><option value="matrix">비교표</option><option value="docs">문서 3단</option><option value="editorial">잡지형</option></select></label></header>
<div class="shell"><aside id="sidebar" aria-label="요청 종류 선택"></aside><main id="main"></main></div>
<dialog id="source-dialog"><div class="dialog-head"><h2 id="source-title"></h2><button id="close-source" aria-label="코드 근거 닫기">닫기 ×</button></div><pre id="source-code"></pre></dialog>
<script id="flow-data" type="application/json">${JSON.stringify(payload).replace(/</g,'\\u003c')}</script><script>${JS}</script><script>${fs.readFileSync(path.join(BUILD,'v7-card.js'),'utf8')}</script><script>${fs.readFileSync(path.join(BUILD,'v8-design.js'),'utf8')}</script></body></html>`;
fs.writeFileSync(target,html,'utf8');
fs.writeFileSync(path.join(BUILD,'v2-code-snapshot.json'),JSON.stringify(SNAP),'utf8');
if(process.argv.includes('--refresh-manifest'))fs.writeFileSync(manifestPath,JSON.stringify(hashes,null,2)+'\n','utf8');
console.log(JSON.stringify({file:target,scenarios:scenes.length,nodes:order.filter(x=>x[0]!=='common').length,maxBoxes:Math.max(...scenes.map(s=>s.steps.length)),bytes:Buffer.byteLength(html),sources:Object.keys(evidence).length}));



