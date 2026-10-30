// 단계 카드 — 단계에 마우스를 올리면 뜨는 카드의 입력 · 결과 · 예시와, 코드에서 자동으로 찾는 함수 이름 · 지시문 판.
// 입력 · 결과 · 예시는 자주 지나는 단계만 적는다. 없는 단계는 카드에 처리 요약 · 함수 · 지시문만 보인다.
// 사람 단계의 예시는 장면의 예시 문장을 그대로 쓴다.
const IO={
 '사용자가 말을 보낸다':['앱 입력창의 글(팀 채팅은 @매니저를 불러야 함)','서버로 보낸 메시지',null],
 '접수하고 관련 항목을 찾는다':['메시지 · 프로젝트 · 직군 · 채널','저장한 메시지와 낱말이 겹친 관련 항목 최대 3개(임베딩 설정 시 뜻이 가까운 항목 먼저)','"결제 버튼이 안 눌려요" → 관련: #12 결제 오류(열림)'],
 '어떤 일인지 분류한다':['지금 말 · 직군 · 관련 항목','일 종류 · 확신도 · 이유(JSON). 확신도 0.6 미만이면 되묻기','"아이폰에서 결제 버튼이 안 눌려요" → {"intent": "request", "confidence": 0.9, "reason": "결제 버튼 오류 신고"}'],
 '빠진 정보를 확인한다':['요청 글과 같은 사람의 앞선 말 최대 3개','요청 종류와 이미 있는 칸. 빠진 칸은 코드가 계산','"결제 버튼이 안 눌려요" → 빠진 칸: 기기 · 빈도'],
 '정해 둔 질문을 만든다':['빠진 칸 목록(두 가지까지) · 비슷한 항목','고정 질문 글(모델을 부르지 않음)','"이슈로 정리하기 전에 2가지만 확인할게요."'],
 '관련 이슈 검색을 요청한다':['요청 노드 지시문 · 대화','search_tasks 호출 요청(검색 낱말)','query: "결제 버튼"'],
 'GitHub에서 낱말로 찾는다':['검색 낱말','번호 · 제목 · 상태 · 주소 목록','"결제 버튼" → #12 결제 버튼 오류(열림)'],
 '검색 결과를 읽고 이슈 칸을 채운다':['검색 결과 · 대화','create_task 호출 요청(제목 · 종류 · fields 칸)','제목 "아이폰 사파리에서 결제 버튼 무반응", 종류 bug'],
 '이슈 초안을 미리 보여 준다':['create_task 인자','승인 카드(제목 · 팀 형식 본문 · 비슷한 항목)',null],
 '승인 카드에서 결정한다':['승인 카드의 실행 내용 · 대상','승인 또는 거절',null],
 '새 이슈를 실제로 만든다':['승인된 제목 · 본문','새 이슈 번호 · 주소','#21 생성'],
 '실행 결과를 읽고 답한다':['도구 결과(성공 · 실패, 번호 · 주소)','답 글','"#21로 올렸어요. 재현 순서도 적어 뒀어요."'],
 '앱에 답과 결과가 보인다':['답 글 조각 · 도구 결과','채팅 화면의 답과 결과 표',null],
 '캡처를 붙여 요청을 보낸다':['문제 설명 글 + 캡처 이미지','서버로 보낸 메시지와 첨부',null],
 '이미지 속 글자를 읽는다':['캡처 이미지','읽은 글자(줄 단위). 모델에는 이미지 대신 이 글을 넘김','오류 화면 → "로그인 버튼이 눌리지 않아요 / 오류 코드 E-1024"'],
 '직전 질문의 답으로 이어 준다':['직전에 빠진 정보를 물은 기록 · 지금 분류','요청 정리로 이어 가기(빠진 정보 확인은 다시 안 함)','"아이폰 15 사파리예요" → 요청 정리'],
 '진행 상황 검색을 요청한다':['진행 질문 · 진행 답변 노드 지시문','list_tasks · search_tasks 호출 요청','query: "쿠폰"'],
 '직군에 맞는 조회 표를 만든다':['조회 결과','직군별 표. 비개발자 표는 상태를 쉬운 말로 바꾸고 원래 상태 칸을 넘기지 않음','"in progress" → "진행 중"'],
 '조회한 상태를 설명한다':['직군별 조회 표','직군 말투의 답','"쿠폰 오류는 지금 고치는 중이에요."'],
 '관련 결정을 검색하도록 요청한다':['바꾸자는 말 · 통역 노드 지시문','search_tasks 호출 요청','query: "쿠폰 여러 장"'],
 '찾은 근거로 이유와 선택지를 쓴다':['찾은 이슈 · 결정','지금 정한 이유 · 바꾸면 생기는 영향을 쉬운 말로','"쿠폰을 한 장만 쓰기로 한 건 #8 때문이에요. 바꾸면 결제 금액 계산을 고쳐야 해요."'],
 '보고할 글과 도구 인자를 쓴다':['진행 내용 · 진행 보고 노드 지시문','send_progress_report 호출 요청(직군별 글 · 받는 곳)',null],
 '보낼 말과 전송 위치를 검사한다':['보고 글 · 받는 곳','통과하면 승인 카드, 쉬운 말 칸에 개발 용어가 있으면 오류로 돌려보냄',null],
 '회의 녹음을 첨부한다':['녹음 파일','분류하지 않고 회의 정리로 감',null],
 '가능하면 화자를 구분한다':['녹음','화자별 구간(누가 언제 말했나). 실패하면 쉬는 곳에서 자름',null],
 '음성을 글로 받아쓴다':['녹음 조각','[분:초] 화자: 받아쓴 글','[01:09] 화자 2: 일정표 다시 짜서 내일까지 공유할게요.'],
 '받아쓴 글을 저장한다':['받아쓴 글','대화에 남긴 회의 원문(녹음 파일은 지움)',null],
 '회의록과 할 일을 정해진 칸에 넣는다':['받아쓴 글 · 회의 정리 노드 지시문','draft_minutes 호출 요청(결정 · 할 일 · 보류 · 질문 칸)','할 일: 박준호 — 일정표 공유(내일까지)'],
 '내용을 검사하고 카드를 만든다':['회의록 칸','근거 · 이름 · 담당 검사를 통과하면 승인 카드, 아니면 형식 오류',null],
 '회의록 이슈 하나를 만든다':['승인된 회의록','회의록 이슈 번호 · 주소',null],
 '할 일마다 이슈를 만든다':['승인된 할 일 목록','할 일마다 이슈 하나',null],
 '메모를 정리하고 저장할지 묻는다':['글로 받은 회의 메모','사람이 읽는 목록과 "남길까요?" 질문(이번 턴에는 저장 도구 없음)',null],
 '짧게 안내 문장을 쓴다':['지금 말 · 일반 대화 노드 지시문','짧은 답 글',null],
 '범위와 가능한 일을 안내한다':['지금 말 · 범위 안내 노드 지시문','할 수 없는 이유와 할 수 있는 일',null],
 '원하는 일을 한 문장으로 묻는다':['지금 말 · 되묻기 노드 지시문','원하는 일을 묻는 질문 한 문장','"이거 좀 봐 주세요" → "어떤 걸 도와드릴까요?"'],
};
const DEF=[/^\s*(?:async\s+)?def\s+(\w+)/,/^\s*class\s+(\w+)/,/^\s*(?:static\s+)?(?:Future<[^>]*>|void|bool|String|int|[A-Z]\w*(?:<[^>]*>)?\??)\s+(_?[a-z]\w*)\s*\(/,/^function\s+(\w+)/];
function fnName(lines,start,end){
 const hit=i=>{for(const re of DEF){const m=lines[i]?.match(re);if(m)return m[1];}return null;};
 const inside=[];for(let i=start-1;i<end;i++){const n=hit(i);if(n&&!inside.includes(n))inside.push(n);}
 const shown=inside.filter(n=>!n.startsWith('_'));   // __init__ · _ask 같은 안쪽 도우미는 공개 이름이 있으면 뺀다
 if(inside.length)return (shown.length?shown:inside).slice(0,3);
 for(let i=start-2;i>=0;i--){const n=hit(i);if(n)return [n];}   // 긴 함수 안쪽이면 감싼 함수
 return null;
}
function nodePrompts(flowText){
 const out={},lines=flowText.split('\n');
 lines.forEach((l,i)=>{const m=l.match(/^\s*"(\w+)":\s*Node\("(\w+)",\s*"([^"]+)"/);if(!m)return;
  let v=1;for(let j=i;j<lines.length;j++){if(j>i&&/^\s*"\w+":\s*Node\(/.test(lines[j]))break;const vm=lines[j].match(/version=(\d+)/);if(vm){v=Number(vm[1]);break;}}
  out[m[1]]={id:m[2]+'@'+v,name:m[3],line:i+1};});
 const at=re=>lines.findIndex(l=>re.test(l))+1;
 out._classify={id:'CLASSIFY_PROMPT',name:'일 종류 분류',line:at(/^CLASSIFY_PROMPT\s*=/)};
 out._missing={id:'MISSING_PROMPT',name:'빠진 정보 확인',line:at(/^MISSING_PROMPT\s*=/)};
 return out;
}
module.exports=function attachCards(payload,SNAP,evidence,flowFile){
 const prompts=nodePrompts(SNAP[flowFile]);
 const card=(s,group,example)=>{
  const io=IO[s.title];const ref=s.refs[0]&&evidence[s.refs[0]];
  const fn=ref?fnName(SNAP[ref.file].split('\n'),ref.start,ref.end):null;
  let prompt=null;
  if(s.llm){const p=s.title==='어떤 일인지 분류한다'?prompts._classify:s.title==='빠진 정보를 확인한다'?prompts._missing:prompts[group];
   if(p)prompt={id:p.id,name:p.name,where:flowFile+':'+p.line};}
  s.card={in:io?.[0]||null,out:io?.[1]||null,ex:(s.kind==='human'&&example&&/보낸다$/.test(s.title))?example:(io?.[2]||null),
   fn:ref?{name:fn,where:ref.file+':'+ref.start}:null,prompt};
 };
 for(const sc of payload.scenes)for(const s of sc.steps)card(s,sc.group,sc.example);
 for(const k of Object.keys(payload))if(payload[k]&&typeof payload[k]==='object'&&payload[k].title&&payload[k].refs)card(payload[k],null,null);
 return Object.keys(IO).length;
};
