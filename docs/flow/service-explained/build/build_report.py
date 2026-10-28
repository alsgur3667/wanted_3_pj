"""첫 버전 보관용 생성기. 현재 설명은 build_v2.cjs로 만든다."""
from pathlib import Path
from html import escape as E
import hashlib
import json

BUILD = Path(__file__).resolve().parent
ROOT = BUILD.parents[3]
OUT = BUILD
sources = {}
# 첫 버전의 근거 좌표를 현재 코드로 옮긴다. 최신 페이지의 좌표는 build_v2.cjs의 MOVED에서 관리한다.
LEGACY_LINES = {'app/lib/state/chat_controller.dart': {'465:468': [499, 502], '18:27': [18, 27], '90:95': [90, 95], '166:171': [166, 171]}, 'host/agent_host/orchestrator.py': {'195:231': [197, 233], '184:201': [186, 203], '370:394': [372, 396], '426:443': [428, 445], '128:143': [128, 143], '147:160': [147, 162], '255:263': [257, 265], '151:183': [151, 185], '184:187': [186, 189], '384:394': [386, 396], '148:172': [148, 174], '47:47': [47, 47], '213:231': [215, 233], '129:141': [129, 141], '104:112': [104, 112], '318:330': [320, 332], '176:183': [178, 185], '407:428': [409, 430], '232:246': [234, 248], '423:433': [425, 435], '115:117': [115, 117], '201:216': [203, 218], '184:216': [186, 218], '218:231': [220, 233], '218:219': [220, 221]}, 'host/agent_host/flow.py': {'109:114': [113, 118], '207:216': [217, 226], '239:248': [249, 272], '219:226': [229, 236], '251:272': [275, 296], '123:129': [127, 134], '169:173': [179, 183], '130:135': [135, 142], '90:97': [94, 101], '17:19': [18, 20], '31:35': [32, 36], '136:142': [143, 149], '143:147': [150, 157], '174:186': [184, 196], '136:147': [143, 157]}, 'host/agents/tracker/agent.py': {'104:115': [164, 181], '307:312': [401, 406], '88:115': [135, 181], '44:85': [88, 132], '250:263': [328, 341], '275:304': [363, 398], '220:228': [286, 294], '229:247': [295, 313], '118:125': [184, 191], '194:209': [260, 275], '179:187': [245, 253], '235:247': [301, 313], '104:111': [164, 177], '220:221': [286, 287], '275:276': [363, 364]}, 'host/agent_host/__main__.py': {'35:39': [35, 39]}, 'host/agent_host/api.py': {'361:384': [384, 407]}, 'host/agent_host/attachments.py': {'137:160': [137, 160]}, 'host/agent_host/transcribe.py': {'148:151': [148, 151], '179:194': [179, 194], '243:264': [243, 264], '267:272': [267, 272]}, 'host/agent_host/trackers.py': {'112:116': [118, 122], '141:152': [147, 158], '118:139': [124, 145], '328:336': [397, 413]}, 'host/agent_host/minutes.py': {'97:142': [97, 142], '157:189': [157, 189], '171:189': [171, 189], '206:215': [206, 215], '121:136': [121, 136]}, 'host/agents/fileflow/agent.py': {'31:46': [31, 46], '91:111': [91, 111], '155:162': [155, 162], '185:189': [185, 189], '216:232': [216, 232]}, 'app/lib/ui/cards/approval_card.dart': {'58:68': [58, 68]}, 'host/presets/dev.yaml': {'1:7': [1, 7]}, 'host/presets/non_dev.yaml': {'1:8': [1, 9]}, 'host/agent_host/diarize.py': {'87:99': [87, 99]}}
def ref(path, start, end=None):
    end = end or start
    start, end = LEGACY_LINES.get(path, {}).get(f"{start}:{end}", (start, end))
    key = (path, start, end)
    if key not in sources:
        sources[key] = 'source-' + str(len(sources) + 1)
    label = f'{path}:{start}' + (f'–{end}' if end != start else '')
    return f'<a class="ref" href="#{sources[key]}">{E(label)}</a>'

O='host/agent_host/orchestrator.py'
F='host/agent_host/flow.py'
T='host/agents/tracker/agent.py'
M='host/agent_host/minutes.py'
G='host/agent_host/trackers.py'
P='host/agent_host/project.py'
A='host/agent_host/api.py'
C='app/lib/state/chat_controller.dart'
L='host/agent_host/llm.py'
FF='host/agents/fileflow/agent.py'

def para(text, refs=''):
    return '<p>'+text+'</p>' + (f'<p class="evidence">{refs}</p>' if refs else '')

COLORS = {'ai':('#f0eaff','#7956c9','#482b88','AI'),
          'code':('#e8f2ff','#4782bb','#1e4d77','코드'),
          'human':('#fff0d8','#c98323','#805010','사람')}

def svg(name, w, h, nodes, edges, notes=()):
    assert len(nodes) <= 15
    s = [f'<svg class="diagram" role="img" aria-labelledby="{name}-title {name}-desc" viewBox="0 0 {w} {h}" xmlns="http://www.w3.org/2000/svg" data-box-count="{len(nodes)}">',
         f'<title id="{name}-title">{E(name)}</title>',
         f'<desc id="{name}-desc">'+E('。'.join(n[6]+'。'+'、'.join(n[7]) for n in nodes))+'</desc>',
         f'<defs><marker id="arrow-{name}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0 0L10 5L0 10Z" fill="#708194"/></marker></defs>']
    for path, label, tx, ty, dashed in edges:
        s.append(f'<path d="{path}" class="edge" marker-end="url(#arrow-{name})"'+(' stroke-dasharray="5 5"' if dashed else '')+'/>')
        if label:
            s.append(f'<text x="{tx}" y="{ty}" class="edge-label" text-anchor="middle">{E(label)}</text>')
    for x,y,nw,nh,kind,kicker,title,lines in nodes:
        fill,stroke,ink,tag=COLORS[kind]
        s.append(f'<g class="dnode" data-kind="{kind}"><rect x="{x}" y="{y}" width="{nw}" height="{nh}" rx="12" fill="{fill}" stroke="{stroke}" stroke-width="1.4"/>')
        s.append(f'<text x="{x+17}" y="{y+23}" font-size="13" font-weight="700" fill="{ink}">{tag} · {E(kicker)}</text>')
        s.append(f'<text x="{x+17}" y="{y+49}" font-size="18" font-weight="700" fill="#182b3c">{E(title)}</text>')
        for j,line in enumerate(lines):
            s.append(f'<text x="{x+17}" y="{y+73+j*23}" font-size="16" fill="#334d62">{E(line)}</text>')
        s.append('</g>')
    for x,y,text in notes:
        s.append(f'<text x="{x}" y="{y}" class="svg-note">{E(text)}</text>')
    s.append('</svg>')
    return ''.join(s)

def figure(num,title,desc,picture,caption):
    return f'<figure id="figure-{num}"><div class="figure-head"><span class="figure-no">그림 {num}</span><h3>{title}</h3></div><p class="figure-desc">{desc}</p><div class="diagram-scroll">{picture}</div><figcaption>{caption}</figcaption></figure>'

overview=svg('전체-구조',1100,650,[
    (30,25,275,105,'human','입력','팀원',['@매니저에게 글·녹음·캡처']),
    (405,25,290,105,'code','화면','Flutter 앱',['메시지 전송 · 답변과 카드 표시']),
    (795,25,275,105,'code','접수','Python 서버',['호출 여부 확인 · 대화 저장']),
    (795,225,275,120,'ai','판단과 글쓰기','대화 모델',['일 종류 판단 · 도구 선택','초안과 답변 작성']),
    (405,225,290,120,'code','실행 관리','오케스트레이터',['허용 도구·입력값 확인','쓰기 전 승인 대기']),
    (30,225,275,120,'human','쓰는 작업일 때','승인 카드 확인',['승인 또는 거절','조회에는 승인 없음']),
    (405,460,290,120,'code','실제 작업','작업 도구 코드',['검색 · 이슈 생성 · 보고 전송','회의록 검사 · 파일 작업']),
    (795,460,275,120,'code','저장·전송 대상','GitHub 등 / 내 PC',['선택한 작업 도구에 기록','파일 정리는 내 PC에서 실행'])
],[
    ('M305 77H405','전송',355,65,False),
    ('M695 77H795','요청',745,65,False),
    ('M932 130V225','지시문과 재료',1003,187,False),
    ('M795 285H695','도구 호출 요청',745,270,False),
    ('M405 285H305','쓰기 전 확인',355,270,False),
    ('M550 345V460','조회 또는 승인 후',635,410,False),
    ('M167 345V405H465V460','결정 전달',325,392,False),
    ('M695 520H795','실행',745,500,False),
],[(34,623,'실행 결과는 서버가 모델에 돌려주고, 모델이 쓴 답은 앱으로 보낸다.')])

sequence=svg('글-처리-순서',1100,1400,[
    (365,20,430,80,'human','1','@매니저에게 말을 보낸다',[]),
    (365,140,430,80,'code','2','서버가 @매니저 호출을 확인한다',[]),
    (30,140,260,105,'code','호출하지 않았다면','사람 말만 저장',['대화 모델 0회']),
    (365,270,430,105,'code','3','대화·직군·프로젝트를 준비한다',['관련 항목을 낱말로 미리 찾는다']),
    (365,420,430,80,'ai','4 · 도구 없이 1회','요청이 어떤 일인지 분류한다',[]),
    (365,545,430,105,'ai','5 · 해당할 때만 1회','이슈를 만들 정보가 충분한가?',['요청 정리에서, 아직 되묻지 않았을 때']),
    (30,545,260,105,'code','정보가 빠졌다면','정해 둔 질문을 보낸다',['두 가지까지 묻고 이번 턴 종료']),
    (365,700,430,105,'ai','6 · 해당 노드로 호출','답변 또는 도구 요청을 만든다',['노드 지시문 + 허용 도구를 받는다']),
    (365,855,430,80,'code','7 · 도구를 요청했다면','도구·입력값·설정을 확인한다',[]),
    (365,985,430,80,'human','8 · 승인이 필요한 도구','미리보기를 보고 승인한다',[]),
    (365,1115,430,80,'code','9','도구를 실행하고 결과를 저장한다',[]),
    (365,1250,430,110,'ai','10 · 도구 결과를 받은 다음 호출','실행 결과를 읽고 답한다',['더 할 일이 있으면 도구를 다시 요청'])
],[
    ('M580 100V140','',0,0,False),
    ('M365 180H290','호출 없음',327,166,False),
    ('M580 220V270','호출 있음',651,252,False),
    ('M580 375V420','',0,0,False),
    ('M580 500V545','처음 요청 정리',674,531,False),
    ('M365 596H290','정보 부족',327,582,False),
    ('M580 650V700','정보 충분',651,683,False),
    ('M795 461H870V741H795','5번 생략',923,529,True),
    ('M580 805V855','도구 필요',651,837,False),
    ('M580 935V985','승인 필요',650,969,False),
    ('M580 1065V1115','승인함',643,1099,False),
    ('M365 895H320V1155H365','',0,0,False),
    ('M580 1195V1250','결과를 모델에 전달',689,1229,False),
    ('M795 775H1020','',0,0,True),
],[(35,850,'조회는 8번을 건너뛴다.'),(35,887,'거절하면 실행하지 않고'),(35,910,'거절 결과를 모델에 준다.'),
   (835,820,'도구가 없으면 6번의 답을 보내고'),(835,845,'끝낸다. 추가 모델 호출은 없다.'),
   (37,1388,'도구를 더 쓰면 7~10번을 반복한다. 한 턴의 도구 호출 한도는 기본 8개다.')])

meeting=svg('회의-처리-순서',1100,650,[
    (25,25,295,120,'human','1','회의 녹음을 첨부한다',['팀 채팅에서는 @매니저와 함께','글 메모의 경우는 아래 설명 참고']),
    (402,25,295,120,'code','2','녹음을 짧은 조각으로 나눈다',['화자 구분은 설정돼 있으면 실행','안 되면 쉼을 기준으로 나눈다']),
    (780,25,295,120,'ai','3 · 받아쓰기 모델','조각마다 글로 받아쓴다',['대화 모델 호출과 별도','녹음 길이에 따라 호출 수가 달라짐']),
    (780,245,295,120,'code','4','시각·화자가 붙은 글을 준비한다',['일 종류 분류를 건너뛴다','이 녹음만 회의 정리 모델에 전달']),
    (402,245,295,120,'ai','5 · 대화 모델','회의 내용을 정해진 칸에 넣는다',['결정·보류·할 일·질문','담당·근거 문장·시각도 함께']),
    (25,245,295,120,'code','6 · minutes.py','근거·이름·중복을 확인한다',['잘못된 칸은 수정 요청','회의록과 할 일 목록을 만든다']),
    (25,465,295,120,'human','7','회의록과 할 일을 한 번 승인한다',['draft_minutes의 승인 카드','거절하면 외부에 쓰지 않는다']),
    (402,465,295,120,'code','8 · GitHub를 골랐다면','회의록과 할 일 이슈 생성',['모두 요청자가 고른 저장소에 생성','담당은 본문에 적고 자동 할당 안 함']),
    (780,465,295,120,'ai','9 · 도구 결과 다음 호출','실제로 저장한 결과를 알린다',['실패한 할 일도 따로 알린다','도구 결과를 보고 답을 작성'])
],[
    ('M320 85H402','',0,0,False),('M697 85H780','',0,0,False),
    ('M927 145V245','',0,0,False),('M780 305H697','',0,0,False),
    ('M402 305H320','',0,0,False),('M172 365V465','',0,0,False),
    ('M320 525H402','승인 후',361,510,False),('M697 525H780','',0,0,False),
],[(30,630,'AI가 내용을 나누고, 코드가 검사하고, 사람이 저장을 승인한다.')])

node_rows=[
    ('요청 정리 · request','비슷한 이슈 검색을 요청하고 초안을 쓴다.','search_tasks → create_task','낱말 검색 → 사람 승인 후 이슈 1개 생성'),
    ('진행 답변 · status','이슈·PR을 조회해 진행 상황을 설명한다.','list_tasks / search_tasks / list_pulls','조회만 한다. 승인 없이 결과를 돌려준다.'),
    ('통역 · change','관련 결정을 찾고 이유와 선택지를 설명한다.','search_tasks','관련 항목을 조회한다. 이슈 생성 도구는 없다.'),
    ('진행 보고 · report','쉬운 말 보고와 개발 메모를 작성한다.','send_progress_report','사람 승인 후 #진행과 팀 작업 도구에 전송'),
    ('회의 정리 · meeting','회의를 항목으로 나누고 근거를 붙인다.','draft_minutes / save_minutes / create_task','코드가 검사한다. 사람 승인 후 회의록·할 일 생성'),
    ('파일 정리 · files','검색 조건이나 정리 도구를 선택한다.','fileflow 도구들','조회·계획 / 승인 후 이동·되돌리기·내용 색인'),
    ('일반 대화 / 범위 안내 / 되묻기','chat / out_of_scope / unclear로 짧게 답한다.','외부 작업 없음','세 노드 모두 도구 목록이 비어 있다.'),
]
nodes=[]; edges=[]
for i,(title,task,tool,result) in enumerate(node_rows):
    y=40+i*155
    nodes.append((25,y,495,118,'ai',f'{i+1}',title,[task]))
    nodes.append((605,y,470,118,'code',tool,'코드가 하는 일',[result]))
    edges.append((f'M520 {y+59}H605','',0,0,False))
nodes.append((300,1120,500,90,'human','저장·전송·파일 변경 전에','승인 카드에서 승인하거나 거절한다',[]))
nodechart=svg('노드별-역할',1100,1240,nodes,edges)

content=[]
content.append('''<header><div class="eyebrow">코드를 읽고 쓴 서비스 설명 · 2026.10.27</div>
<h1>@매니저에게 말을 보내면<br>AI와 코드는 무엇을 할까</h1>
<p class="lead">AI는 말을 이해하고, 필요한 도구와 글을 고른다.<br>코드는 검색·저장·전송을 실행한다. 승인이 필요한 작업은 사람의 결정을 기다린다.</p>
<p class="scope">현재 폴더의 <code>host/</code>와 <code>app/</code>를 직접 읽었다. <code>docs/service-flow.md</code>는 읽지 않았다.<br>이 설명은 코드에서 확인한 동작을 다룬다. 운영 중인 서버의 설정과 실제 응답 품질은 확인하지 않았다.</p>
<nav aria-label="문서 목차"><a href="#structure">전체 구조</a><a href="#sequence">처리 순서·호출 수</a><a href="#nodes">노드별 동작</a><a href="#roles">직군별 답변</a><a href="#claims">알고 있던 내용 확인</a><a href="#evidence">코드 근거</a></nav>
<div class="legend"><span class="ai">보라 · AI가 판단하고 쓴다</span><span class="code">파랑 · 코드가 실행한다</span><span class="human">주황 · 사람이 입력하고 승인한다</span></div></header>''')

content.append('<section id="structure"><div class="section-num">01</div><h2>매니저 한 명 안에서 역할을 나눈다</h2>')
content.append(para('앱이 AI 모델을 직접 부르지는 않는다. 앱은 메시지를 Python 서버로 보낸다. 서버의 <strong>오케스트레이터</strong>는 처리 순서를 관리하는 코드다. 모델을 부르고, 도구 사용을 확인하고, 실행 결과를 다시 모델에 건넨다.', ref(C,465,468)+ref(O,195,231)))
content.append(para('<strong>노드</strong>는 요청 종류별 지시문과 허용 도구를 묶은 처리 단위다. 버그 신고는 ‘요청 정리’, 진행 질문은 ‘진행 답변’으로 간다. 노드마다 별도 AI 서버가 생기는 구조는 아니다. 같은 <code>self.llm</code>에 다른 지시문과 도구 목록을 준다.',ref(F,109,114)+ref(O,184,201)))
content.append(figure(1,'전체 구조','읽는 방향은 위에서 아래다. 화살표는 요청이나 실행 지시가 가는 방향이다.',overview,'앱·서버·모델·도구를 구분한 그림이다. 도구의 실행 결과와 모델의 답변은 반대 방향으로 돌아온다.'))
content.append(para('<strong>도구</strong>는 모델이 사용을 요청할 수 있는 코드 함수다. 예를 들어 <code>create_task</code>는 이슈를 만드는 함수다. 모델은 함수 이름과 넣을 값을 제안한다. 실제 실행은 서버가 맡는다. 이름에 ‘에이전트’가 붙은 <code>tracker/agent.py</code>도 이 경로에서는 Python 함수 묶음이며, 안에서 대화 모델을 다시 부르지 않는다.',ref(T,104,115)+ref(T,307,312)+ref(O,370,394)+ref(O,426,443)))
content.append(para('팀 서버와 내 PC 서버를 따로 둘 수도 있다. 앱은 프로젝트 채팅을 팀 서버로, 개인 대화와 파일 정리를 내 PC 서버로 보낸다. 둘이 같은 주소이면 한 서버를 쓴다. 이 PC에서 실제로 서버를 둘로 나눠 띄웠는지는 <strong>확인 못 함</strong>.',ref(C,18,27)+ref(C,90,95)))
content.append('</section>')

content.append('<section id="sequence"><div class="section-num">02</div><h2>글은 먼저 분류하고, 녹음은 바로 회의 정리로 간다</h2>')
content.append(para('일반 실행 명령인 <code>python -m agent_host</code>는 노드 분류를 기본으로 켠다. 아래 글 처리 순서와 호출 수는 이 설정을 기준으로 한다. <code>AGENT_HOST_FLOW=0</code>이면 글의 분류·빠진 정보 확인을 생략하고, 공통 지시문과 도구 목록으로 모델을 부른다. 녹음은 이 설정과 관계없이 회의 정리 노드를 탄다.',ref('host/agent_host/__main__.py',35,39)+ref(O,128,143)))
content.append(figure(2,'글 한 번을 처리하는 순서','팀 채팅에서 @매니저를 부른 경우다. 점선은 조건에 따라 건너뛰는 길이다.',sequence,'‘턴’은 사람이 메시지 하나를 보낸 뒤 처리가 끝날 때까지를 뜻한다. 사람의 승인을 기다리는 동안에는 모델을 계속 부르지 않는다.'))
content.append('<div class="reading"><h3>순서에서 알아둘 점</h3>')
content.append(para('팀 채팅에 <code>@매니저</code>가 없으면 말만 저장하고 끝낸다. 일반 채널·개인 대화에는 이 조건이 적용되지 않는다. 캡처를 붙이면 <strong>OCR</strong>(이미지에서 글자를 읽는 기능)로 얻은 글을 모델에 보낸다. 현재 이 경로는 캡처 그림 자체를 모델에 보내지 않는다.',ref(A,361,384)+ref('host/agent_host/attachments.py',137,160)))
content.append(para('글 분류 전에 관련 항목을 최대 3개 찾는다. 이 검색은 코드가 자동으로 한다. 이어서 AI가 현재 메시지와 직군, 관련 항목을 보고 일 종류 하나를 고른다. 답 형식이 깨졌거나, 유효한 확신도 값이 0.6보다 낮으면 ‘되묻기’로 보낸다. 확신도는 모델이 적은 값이며 실제 정확도를 측정한 수치는 아니다.',ref(O,147,160)+ref(O,255,263)+ref(F,207,216)+ref(F,239,248)))
content.append(para('버그·기능·디자인 요청은 AI에게 빠진 정보를 한 번 더 판단하게 한다. 빠진 것이 있으면 코드는 준비된 질문 중 두 가지까지만 골라 보낸다. 그 턴은 이슈 초안을 만들기 전에 끝난다. 같은 대화에서 이미 한 번 물었다면 또 묻지 않는다. 다음 메시지도 분류하지만, 직전 질문의 답이 ‘일반 대화’나 ‘되묻기’로 분류되면 요청 정리로 이어 준다.',ref(O,151,183)+ref(F,219,226)+ref(F,251,272)))
content.append(para('각 노드는 모델이 쓸 수 있는 도구를 제한한다. 코드는 실행 직전에도 다시 확인한다. 다만 ‘검색 후 초안 작성’ 같은 업무 순서는 주로 <strong>프롬프트</strong>(모델에게 주는 지시문)로 안내한다. 코드가 모든 업무 순서를 자동으로 강제하는 것은 아니다.',ref(F,123,129)+ref(O,184,187)+ref(O,384,394)))
content.append('</div><h3>AI 모델을 몇 번 부르는가</h3>')
content.append(para('아래는 <strong>대화 모델을 부르는 횟수</strong>다. 검색이나 이슈 생성 같은 코드 함수의 실행 횟수와 다르다. 도구 결과를 받은 뒤에는 대화 모델을 다시 부른다. 이때 결과를 읽고 답하거나, 다음 도구를 요청한다.',ref(O,195,231)))
content.append('''<div class="table-scroll"><table><thead><tr><th>상황</th><th>대화 모델 호출 수</th><th>무엇을 시키는가</th></tr></thead><tbody>
<tr><td>팀 채팅에서 @매니저를 부르지 않음</td><td><strong>0회</strong></td><td>사람의 말만 저장한다.</td></tr>
<tr><td>도구가 필요 없는 인사·사용법 안내</td><td><strong>2회</strong></td><td>분류 1회 → 해당 노드에서 답변 1회</td></tr>
<tr><td>진행 질문에서 도구 1개를 조회하고 끝냄</td><td><strong>3회</strong></td><td>분류 → 조회 도구 요청 → 결과를 읽고 답변</td></tr>
<tr><td>첫 요청에서 빠진 정보를 되묻고 끝냄</td><td><strong>2회</strong></td><td>분류 → 정보 확인. 질문 문장은 코드가 만든다.</td></tr>
<tr><td>첫 요청에 정보가 충분함</td><td><strong>3회 + 결과를 받은 뒤 재호출한 횟수</strong></td><td>분류 → 정보 확인 → 노드의 첫 호출 → 결과마다 재호출</td></tr>
<tr><td>이미 되물었던 대화에서 요청을 이어감</td><td><strong>2회 + 재호출한 횟수</strong></td><td>분류 → 노드의 첫 호출. 정보 확인 호출은 생략한다.</td></tr>
<tr><td>회의 녹음에서 회의록 도구 1개가 성공함</td><td><strong>2회</strong> + 별도 받아쓰기</td><td>구조화된 회의록 작성·도구 요청 → 저장 결과를 읽고 답변</td></tr>
</tbody></table></div>''')
content.append(para('예를 들어 첫 버그 요청에 정보가 충분하고, AI가 검색 → 생성 → 결과 답변을 각각 나눠 진행하면 <strong>5회</strong>다. 분류 1회, 정보 확인 1회, 검색 요청 1회, 검색 결과를 보고 생성 요청 1회, 생성 결과 답변 1회다. 이는 가능한 경로의 계산 예시이며, 고정된 호출 횟수는 아니다.',ref(O,148,172)+ref(O,195,231)))
content.append(para('모델은 한 응답에서 도구 여러 개를 요청할 수도 있다. 서버는 그 도구를 차례로 실행한 뒤 모델을 다시 부른다. 따라서 ‘도구 1개마다 무조건 모델 1회 추가’로 세면 맞지 않는다. 한 턴에서 도구를 8개 넘게 요청하면 기본 설정에서는 오류로 멈춘다. 오류·재시도까지 포함한 실제 외부 요청 수는 <strong>확인 못 함</strong>.',ref(O,47)+ref(O,213,231)+ref(L,93,106)))

content.append(figure(3,'회의 녹음을 처리하는 순서','받아쓰기 모델과 대화 모델은 하는 일이 다르다. 녹음은 일 종류 분류를 생략한다.',meeting,'회의록 1개와 할 일 N개의 생성은 draft_minutes 도구 한 번 안에서 실행된다. 이슈 N개를 만든다고 AI를 N번 부르는 것은 아니다.'))
content.append(para('받아쓰기는 <strong>STT</strong>(소리를 글로 옮기는 기능)다. 코드는 녹음을 최대 약 30초 단위로 나누고 조각마다 받아쓰기 모델에 보낸다. 화자 구분이 설정돼 있으면 누가 말했는지 구간을 나누고, 실패하면 쉼을 기준으로 나눈다. 조각이 일부 실패하면 ‘확인 필요’로 남기고, 서버가 꺼졌거나 전부 실패하면 회의 정리 전에 멈춘다.',ref('host/agent_host/transcribe.py',148,151)+ref('host/agent_host/transcribe.py',179,194)+ref('host/agent_host/transcribe.py',243,264)+ref(O,129,141)))
content.append(para('녹음은 받아쓴 뒤 삭제를 시도한다. 받아쓴 글은 대화에 남긴다. 녹음 회의 정리를 할 때는 같은 방의 예전 대화 대신 이번 녹음만 모델에 보낸다. 글로 붙인 회의 메모는 먼저 정리해 보여 주고 이슈로 남길지 묻도록 지시한다. 사용자가 원하면 저장 도구의 승인 카드도 거친다.',ref(O,104,112)+ref(O,318,330)+ref(F,169,173)))
content.append('</section>')

content.append('<section id="nodes"><div class="section-num">03</div><h2>노드는 AI에게 할 일과 쓸 도구를 정해 준다</h2>')
content.append(figure(4,'노드마다 AI와 코드가 하는 일','왼쪽은 AI가 하는 판단·작성이다. 오른쪽은 허용된 도구 코드가 실행하는 일이다. 마지막 줄은 도구가 없는 세 노드를 묶었다.',nodechart,'이름은 flow.py의 노드 이름을 따랐다. 오른쪽의 ‘사람 승인 후’는 실제 외부 작업 전에 승인 카드가 뜬다는 뜻이다.'))
content.append('<div class="node-details">')
details=[
('요청 정리: 버그·기능·디자인 요청을 이슈로 만든다',
 'AI는 핵심 낱말 1~2개로 비슷한 이슈를 찾아보고 제목과 본문을 쓴다. 이미 열린 같은 이슈가 있으면 새로 만들지 먼저 묻도록 지시받는다. 생성 도구의 미리보기도 비슷한 항목을 다시 찾아 보여 준다. 중복 여부를 코드가 확정해 생성을 막는 방식은 아니다. 사람이 승인하면 요청자가 고른 작업 도구에 새 항목을 만든다.',
 ref(F,123,129)+ref(T,88,115)),
('진행 답변: 조회한 상태를 바탕으로 답한다',
 '이슈 목록·낱말 검색·열린 PR 목록을 쓴다. PR은 코드 변경안을 검토해 달라는 요청이다. 현재 목록 코드는 초안 PR을 ‘작성 중’, 나머지 열린 PR을 ‘리뷰 대기’로 표시한다. 실제 리뷰 승인 여부나 검토 요청자를 따로 확인하는 코드는 이 도구에서 확인되지 않았다. 조회 도구가 돌려주는 열에는 번호·제목·상태·주소가 있으며 담당자·예정일은 없다. 제목이나 본문 등에서 확인되지 않는 담당·일정은 답에 만들지 않도록 지시한다.',
 ref(F,130,135)+ref(T,44,85)+ref(G,112,116)+ref(F,90,97)),
('통역: 기술 설명이나 결정 변경의 이유를 풀어 준다',
 '분류 지시문은 기술 설명을 쉽게 해 달라는 부탁도 change로 보낸다. 이 노드는 관련 이슈를 검색하고 이유·영향·선택지를 설명하도록 지시한다. 다만 노드 본문은 ‘이미 정한 결정을 바꾸자는 요청’을 중심으로 쓰여 있다. 이 노드에는 이슈를 만드는 도구가 없고, 별도 통역 모델을 부르는 코드도 없다.',
 ref(F,17,19)+ref(F,31,35)+ref(F,136,142)),
('진행 보고: 쉬운 말 보고를 팀에 보낸다',
 'AI가 쉬운 말 보고(plain)와 개발 메모(detail), 관련 항목 번호(ref)를 만든다. 승인 후 코드는 앱의 #진행 채널에는 쉬운 말만 남긴다. 팀원들이 고른 작업 도구에는 쉬운 말과 개발 메모를 함께 남긴다. 같은 도구·대상은 한 번만 쓴다. ref가 있고 요청자와 같은 도구·대상이면 댓글, 그 외에는 새 항목을 만든다. GitHub를 쓰면 각각 이슈 댓글 또는 새 이슈가 생긴다.',
 ref(F,143,147)+ref(T,250,263)+ref(T,275,304)+ref(P,117,138)),
('회의 정리: 모델이 나눈 내용을 코드가 확인한다',
 'AI는 제목·배경·화자와 결정·보류·할 일·질문을 JSON(이름 붙은 칸으로 값을 보내는 형식)으로 만든다. minutes.py는 근거 문장과 시각을 확인하고, 글에 없는 이름을 지우고, 추정한 직무에 ‘추정’을 붙인다. 결정과 보류가 겹치면 결정에서 뺀다. 사람만 못 정한 일은 ‘할 일’로 옮긴다. 근거가 없는 내용은 ‘확인 필요’라고 표시하며, 저장을 모두 막지는 않는다. 내용의 진실성과 누락을 완전히 검증하는 단계는 아니다.',
 ref(T,220,228)+ref(M,97,142)+ref(M,157,189)),
('파일 정리: 검색과 계획은 코드로, 실제 변경은 승인 뒤에 한다',
 'AI가 이름·내용 검색이나 정리 계획 도구를 고른다. 코드는 설정한 폴더를 검사하고 파일을 찾거나 이동 계획을 만든다. 이동·되돌리기·내용 색인(검색용으로 글을 미리 모으는 작업)은 승인 카드가 필요하다. GitHub에는 쓰지 않는다. 팀 서버와 내 PC 서버를 나눴을 때 개인 대화는 내 PC 서버로 가며, 해당 서버에 fileflow 도구와 폴더 설정이 있어야 실행할 수 있다.',
 ref(FF,31,46)+ref(FF,91,111)+ref(FF,155,162)+ref(FF,185,189)+ref(FF,216,232)+ref(C,90,95)),
('일반 대화·범위 안내·되묻기: 글로 답하고 끝낸다',
 '일반 대화(chat)는 인사·사용법·조언을 짧게 답한다. 범위 안내(out_of_scope)는 할 수 없는 일을 알리고 가능한 일을 안내한다. 되묻기(unclear)는 원하는 일이 무엇인지 한 문장으로 묻는다. 세 노드 모두 외부 작업 도구를 주지 않는다. 요청 정리에서 빠진 정보를 묻는 고정 질문과, 이 되묻기 노드의 모델 답변은 서로 다른 경로다.',
 ref(F,174,186)+ref(O,176,183)),
]
for title,text,refs in details:
    content.append('<article><h3>'+title+'</h3>'+para(text,refs)+'</article>')
content.append('</div><div class="callout"><h3>회의록 저장에서 실제로 생기는 것</h3>')
content.append(para('GitHub를 고른 경우, <code>draft_minutes</code>는 <strong>[회의록] 제목의 이슈 하나</strong>를 먼저 만들고 <strong>할 일 하나마다 이슈 하나</strong>를 추가한다. 회의록에는 ‘회의록’ 라벨을 요청하지만, 라벨을 붙이지 못해 422 응답이 오면 라벨 없이 저장한다. 할 일 본문에는 담당·기한·근거·회의록 번호를 적는다. 모두 요청자가 고른 저장소에 만들며 직무별 저장소로 나누지 않는다.',ref(T,229,247)+ref(M,171,189)+ref(G,141,152)))
content.append(para('업무별 묶음은 회의록의 <strong>‘할 일(업무별)’ 글</strong>에 나타난다. GitHub 이슈를 담당자 계정에 연결하는 <code>assignees</code> 값은 보내지 않는다. 담당자의 이름을 본문에 적는 것과 GitHub의 담당자로 지정하는 것은 다르다. 회의록을 PR로 저장하는 기능도 현재 도구는 허용하지 않는다.',ref(M,206,215)+ref(G,141,152)+ref(T,118,125)))
content.append(para('회의록 형식이 잘못되면 코드는 오류를 모델에 돌려줘 수정을 요청한다. 두 번째부터는 글 회의록을 <code>save_minutes</code>로, 할 일을 <code>create_task</code>로 각각 만들라고 안내한다. 이 경우 도구마다 승인 카드가 따로 뜰 수 있다. 일부 할 일 생성이 실패하면 이미 만든 회의록과 성공한 이슈는 남고, 실패한 항목만 따로 알려 준다.',ref(T,194,209)+ref(T,179,187)+ref(T,235,247)))
content.append('</div><h3>승인은 실제 실행 직전에 받는다</h3>')
content.append(para('조회·검색은 승인 없이 실행한다. 쓰는 도구에는 <code>requires_approval=True</code>라는 표시가 있다. 서버가 먼저 미리보기를 만들고, 앱이 ‘거절’과 ‘승인하고 실행’ 버튼을 보여 준다. 사람의 선택이 오기 전에는 실제 실행 함수로 넘어가지 않는다. ‘진행 보고를 보낼까요?’ 같은 AI 문장만으로 승인을 대신하지 않는다.',ref(T,104,111)+ref(T,220,221)+ref(T,275,276)+ref(O,407,428)+ref('app/lib/ui/cards/approval_card.dart',58,68)))
content.append(para('거절하면 거절 결과를 모델에 돌려준다. 연결이 끊기면 대기 중인 승인은 거절로 끝낸다. 이미 실행을 시작한 도구는 연결이 끊겨도 끝날 수 있으므로, 기록에 ‘실행되었을 수 있음’을 남긴다.',ref(O,232,246)+ref(O,423,433)))
content.append('</section>')

content.append('<section id="roles"><div class="section-num">04</div><h2>개발자와 비개발자는 같은 모델에 다른 지시문을 준다</h2>')
content.append(para('앱은 계정을 고르면 그 계정의 직군을 <strong>프리셋</strong>(미리 정해 둔 응답 설정)으로 선택한다. 서버는 그 프리셋의 기본 지시문에 프로젝트·말하는 사람·채널 정보와 노드 지시문을 덧붙인다. 개발자 답변을 먼저 완성한 뒤 별도 번역 모델로 바꾸는 방식은 이 경로에서 확인되지 않는다.',ref(C,166,171)+ref(O,115,117)+ref(O,184,187)))
content.append('''<div class="table-scroll"><table><thead><tr><th>비교할 것</th><th>개발자 · dev</th><th>비개발자 · non_dev</th></tr></thead><tbody>
<tr><td>기본 말투</td><td>개발 용어를 그대로 쓴다. 짧게 답한다.</td><td>개발 용어를 쉬운 말로 푼다.</td></tr>
<tr><td>중심에 둘 정보</td><td>이슈·PR 번호, 경로, 개수 같은 근거</td><td>일정, 담당, 영향. 확인된 정보만 쓴다.</td></tr>
<tr><td>진행 질문</td><td>이슈·PR 번호와 상태를 중심으로 답한다.</td><td>무엇이 진행됐고 누가 맡으며 무엇이 남았는지 설명한다.</td></tr>
<tr><td>허용되는 도구 묶음</td><td>fileflow, tracker</td><td>fileflow, tracker — 개발자 설정과 같다.</td></tr>
<tr><td>모델 선택</td><td colspan="2">이 코드에서는 서버가 만든 같은 LLM 객체를 쓴다. 직군마다 모델을 바꾸는 분기는 없다.</td></tr>
</tbody></table></div>''')
content.append('<p class="evidence">'+ref('host/presets/dev.yaml',1,7)+ref('host/presets/non_dev.yaml',1,8)+ref(F,130,135)+ref('host/agent_host/__main__.py',35,39)+'</p>')
content.append(para('응답 지시문이 다르다고 정확성이 보장되는 것은 아니다. 특히 현재 상태 조회 결과에는 담당자나 예정일이 별도 칸으로 오지 않는다. 지시문은 일정·담당을 지어내지 말라고 하지만, 모든 답변의 사실 여부를 코드로 다시 검사하는 단계는 확인되지 않았다. 실제 모델이 직군에 맞게 얼마나 잘 답하는지는 <strong>확인 못 함</strong>.',ref(T,44,85)+ref(F,90,97)+ref(O,201,216)))
content.append('<div class="example"><div class="eyebrow">차이를 이해하기 위한 작성 예 · 실제 모델 출력 아님</div><p>조회 결과가 ‘#27 로그인 오류 / 열림’뿐이라면:</p><div class="two-col"><div><h3>개발자에게</h3><p>“#27 로그인 오류 이슈가 열려 있습니다. 완료 일정은 확인되지 않았습니다.”</p></div><div><h3>비개발자에게</h3><p>“로그인 오류가 아직 해결됐다고 표시되지는 않았습니다. 언제 끝나는지는 확인되지 않았습니다.”</p></div></div></div>')
content.append('</section>')

content.append('<section id="claims"><div class="section-num">05</div><h2>알고 있던 네 가지를 코드와 대조했다</h2>')
claims=[
('다름','관련 이슈·PR은 임베딩 모델과 벡터 DB로 찾는다',
 '현재 GitHub 검색은 최근 이슈·PR 최대 100개의 제목·본문에서 낱말을 대조한다. 관련 항목 추천도 두 글자 이상 낱말이 겹친 개수로 순서를 매기며, 이 경로에는 문장을 숫자로 바꾸는 임베딩 모델이나 벡터 DB(그 숫자를 비교해 찾는 저장소)를 쓰지 않는다.',
 ref(G,118,139)+ref(G,328,336)+ref(O,255,263)),
('다름','비개발자용 쉬운 말 변환은 환각·누락 때문에 중단됐다',
 '현재 코드에는 비개발자 지시문, 통역 노드, 쉬운 말 진행 보고 도구가 살아 있다. 과거 중단 여부와 환각(근거 없는 내용을 만드는 현상)·누락이 중단 사유였는지는 현재 실행 코드만으로는 확인 못 함.',
 ref('host/presets/non_dev.yaml',1,8)+ref(F,136,147)+ref(T,275,304)),
('일부만 맞음','회의 결과는 팀별로 이슈를 만들고 담당자에게 할당한다',
 '승인 후 회의록 하나와 할 일별 이슈를 만들고, 회의록의 할 일은 직무별로 묶는다. 이슈는 모두 요청자가 고른 저장소에 만들며 담당 이름을 본문에만 적는다. 팀별로 저장소를 나누거나 GitHub 담당자 계정에 자동 할당하지 않는다.',
 ref(T,229,247)+ref(P,108,112)+ref(M,171,189)+ref(M,206,215)+ref(G,141,152)),
('다름','최종 응답을 다듬는 별도 프롬프트·단계가 있다',
 '도구 실행 뒤 모델을 다시 부르는 단계는 있다. 하지만 같은 system 지시문과 도구 목록으로 이어서 호출하며, 답을 다듬는 전용 프롬프트로 바꾸지는 않는다. 도구 요청이 없는 답이 나오면 그대로 전송하고 끝낸다.',
 ref(O,184,216)+ref(O,218,231)),
]
for status,claim,actual,refs in claims:
    cl='partial' if status=='일부만 맞음' else 'different'
    content.append(f'<article class="claim"><span class="verdict {cl}">{status}</span><h3>{claim}</h3>'+para(actual,refs)+'</article>')
content.append(para('‘임베딩’이라는 이름은 화자를 구분하는 음성 처리 코드에는 있다. 이것은 같은 목소리인지 구별하기 위한 값이며, 이슈·PR을 찾는 검색과는 다른 경로다. 또한 <code>after/tracker.도구명</code>은 모델 호출 기록의 이름이다. 최종 다듬기 프롬프트의 이름이 아니다.',ref('host/agent_host/diarize.py',87,99)+ref(O,218,219)+ref(L,98,101)))
content.append('</section>')

content.append('<section id="limits"><div class="section-num">06</div><h2>코드만으로는 여기까지 확인할 수 있다</h2>')
content.append('''<p>코드는 의도한 처리 순서와 실제 실행 함수를 보여 준다. 운영 서버의 현재 설정이나 모델이 항상 지시를 지키는지는 보여 주지 않는다.</p>
<ul class="limits"><li><strong>확인 못 함 · 현재 모델 이름과 서버 상태.</strong> 모델 이름·주소는 실행 환경에서 받는다. 실제로 어떤 모델이 연결돼 있는지, 받아쓰기·화자 구분이 켜져 있는지는 확인하지 않았다.</li>
<li><strong>확인 못 함 · 과거 통역 중단 이력.</strong> 현재 코드에서 기능이 남아 있는 것은 확인했다. 언제 무엇을 중단했는지와 그 이유는 이 분석에서 확인하지 않았다.</li>
<li><strong>확인 못 함 · 실제 결과의 정확도·누락·지연.</strong> 실서비스 모델과 GitHub에 요청을 보내지 않았다. 회의록 검사는 이름·근거·중복 등을 일부 확인하며, 모든 내용의 정확성과 완전성을 보증하지 않는다.</li></ul>''')
content.append('<p class="evidence">'+ref('host/agent_host/__main__.py',35,39)+ref('host/agent_host/transcribe.py',267,272)+ref(M,121,136)+'</p>')
content.append('<div id="verification-note" class="verification">확인한 테스트: 회의록 검사·GitHub 연결·작업 도구의 기존 테스트 66개 통과. 가짜 연결로 실행했으며 실제 GitHub에는 쓰지 않았다. 비동기 흐름 테스트는 실행이 끝나지 않아 중단했다. 전체 흐름 테스트 통과로 보지는 않는다.</div></section>')

content.append('<section id="evidence"><div class="section-num">07</div><h2>근거를 직접 확인할 수 있다</h2><p>본문의 파일·줄 번호를 누르면 아래 원문으로 이동한다. 줄 번호는 분석 당시 파일 기준이다. 코드 조각도 이 HTML에 들어 있어 원본 폴더 없이 읽을 수 있다.</p>')
for (path,start,end),anchor in list(sources.items()):
    lines=(ROOT/path).read_text(encoding='utf-8').splitlines()
    if end>len(lines):
        raise ValueError(f'bad range {path}:{start}-{end} length={len(lines)}')
    snippet='\n'.join(f'{i:>4}  {lines[i-1]}' for i in range(start,end+1))
    content.append(f'<details class="source" id="{anchor}"><summary>{E(path)}:{start}'+(f'–{end}' if start!=end else '')+f'</summary><pre><code>{E(snippet)}</code></pre></details>')
reviewed=sorted(set(p for p,_,_ in sources))
manifest=[{'path':p,'sha256':hashlib.sha256((ROOT/p).read_bytes()).hexdigest()} for p in reviewed]
content.append('<details class="manifest"><summary>분석에 인용한 파일 목록과 식별값</summary><p>같은 파일인지 비교할 수 있도록 SHA-256 해시(파일 내용에서 계산한 식별값)를 적었다.</p><pre>'+E('\n'.join(f"{m['path']}\n  {m['sha256']}" for m in manifest))+'</pre></details></section>')
content.append('<footer>2026.10.27 · host/·app/ 코드 기준 · 프로젝트 소스 수정 없음<br>사용 스킬: plain-docs · superpowers:using-superpowers · superpowers:brainstorming · superpowers:writing-plans · superpowers:verification-before-completion<br>i-have-adhd는 규칙을 확인했으며 저장소의 ‘요청 시’ 설정을 따랐다.</footer>')

CSS='''
:root{--ink:#1c3041;--muted:#546d80;--line:#d8e2e9;--paper:#fff;--bg:#f3f6f9;--ai:#7956c9;--code:#4782bb;--human:#c98323}
*{box-sizing:border-box}html{scroll-behavior:smooth;scroll-padding-top:25px}body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.85 "Malgun Gothic","Apple SD Gothic Neo",sans-serif;word-break:keep-all;overflow-wrap:break-word}main{max-width:1210px;margin:auto;padding:50px 38px 70px}header{padding:15px 10px 35px}.eyebrow{font-size:13px;letter-spacing:.06em;color:var(--muted);font-weight:700}h1{font-size:46px;line-height:1.35;letter-spacing:-.055em;margin:18px 0 25px}h2{font-size:29px;line-height:1.5;letter-spacing:-.04em;margin:2px 0 22px}h3{font-size:20px;line-height:1.65;letter-spacing:-.025em;margin:25px 0 10px}p{margin:13px 0 17px}.lead{font-size:21px;line-height:1.85;max-width:950px}.scope{font-size:14px;color:var(--muted);margin-top:25px}strong{font-weight:700}code{font-family:Consolas,"Malgun Gothic",monospace;font-size:.86em;background:#edf2f6;padding:2px 5px;border-radius:4px}nav{display:flex;flex-wrap:wrap;gap:10px 22px;margin:28px 0}nav a{color:#285b85;font-size:14px;text-decoration:none;border-bottom:1px solid #a5bdd0}.legend{display:flex;flex-wrap:wrap;gap:10px;font-size:13px;font-weight:700}.legend span{padding:5px 12px;border:1px solid;border-radius:99px}.legend .ai{background:#f0eaff;color:#482b88;border-color:#bca8e2}.legend .code{background:#e8f2ff;color:#1e4d77;border-color:#a7c4e4}.legend .human{background:#fff0d8;color:#805010;border-color:#e0bd87}section{background:white;border:1px solid var(--line);border-radius:20px;margin:22px 0;padding:38px 40px 42px;box-shadow:0 5px 20px #29465e04}.section-num{color:var(--muted);font-size:13px;font-weight:700;letter-spacing:.15em}.evidence{font-size:11px;line-height:1.85;margin:6px 0 26px;display:flex;flex-wrap:wrap;gap:1px 14px}.ref{color:#4d6c88;text-decoration:underline;text-underline-offset:3px;word-break:break-all}.ref:hover{color:#1b4f78}figure{margin:30px -15px;background:#fafcfe;border:1px solid #e1e9ee;border-radius:14px;overflow:hidden}.figure-head{display:flex;align-items:center;gap:13px;padding:22px 25px 0}.figure-no{font-size:12px;white-space:nowrap;background:#233b50;color:white;padding:2px 10px;border-radius:5px}.figure-head h3{font-size:21px;margin:0}.figure-desc{font-size:14px;color:var(--muted);padding:0 25px;margin:10px 0 14px}.diagram-scroll{overflow-x:auto;padding:8px 0 0}.diagram{display:block;width:100%;min-width:830px;height:auto;font-family:"Malgun Gothic","Apple SD Gothic Neo",sans-serif}.edge{fill:none;stroke:#708194;stroke-width:1.6}.edge-label{font-size:13px;fill:#546a7b;paint-order:stroke;stroke:#fafcfe;stroke-width:6;stroke-linejoin:round}.svg-note{font-size:14px;fill:#526a7c}figcaption{font-size:13px;color:var(--muted);padding:17px 25px 20px;border-top:1px solid #e1e9ee;line-height:1.8}.reading{border-left:3px solid #a4bed6;padding-left:22px;margin:35px 0}.reading h3{margin-top:0}.table-scroll{overflow:auto;margin:22px 0}table{width:100%;border-collapse:collapse;font-size:14px;line-height:1.8;min-width:670px}th,td{text-align:left;vertical-align:top;border-bottom:1px solid var(--line);padding:14px 16px}th{background:#eef3f7;font-weight:700}td:first-child{width:29%}table td:nth-child(2){width:27%}.node-details article{padding:10px 0 12px;border-bottom:1px solid #e6edf2}.node-details article:last-child{border:0}.node-details article h3{font-size:20px}.callout{background:#f0f5fa;border-left:4px solid #6f9cc2;padding:10px 23px 5px;margin:32px 0}.callout h3{margin-top:12px}.example{border:1px solid var(--line);border-radius:12px;padding:24px;margin-top:28px}.two-col{display:grid;grid-template-columns:1fr 1fr;gap:30px}.two-col h3{font-size:16px;margin-top:7px}.two-col p{font-size:16px}.claim{position:relative;padding:22px 0 23px;border-bottom:1px solid var(--line)}.claim:last-of-type{border:0}.claim h3{font-size:20px;margin:10px 0}.verdict{font-size:13px;font-weight:700;padding:4px 12px;border-radius:5px;background:#f6eae7;color:#884c3c;display:inline-block}.verdict.partial{background:#fff0d8;color:#805010}.limits{padding-left:23px}.limits li{padding:7px 0 12px}.verification{background:#edf4f0;color:#365d4a;padding:18px 23px;font-size:14px;margin-top:25px;border-radius:8px}.source{border:1px solid var(--line);border-radius:7px;margin:9px 0;scroll-margin-top:25px}.source summary,.manifest summary{cursor:pointer;font:12px/1.8 Consolas,"Malgun Gothic",monospace;padding:12px 15px;overflow-wrap:anywhere}.source:target{outline:3px solid #aecee9}.source[open] summary{border-bottom:1px solid var(--line);background:#f2f6f9}.source pre,.manifest pre{font:12px/1.75 Consolas,"Malgun Gothic",monospace;overflow:auto;margin:0;padding:16px;white-space:pre}.source pre code{font:inherit;background:none;padding:0}.manifest{margin:23px 0}.manifest p{font-size:13px}footer{font-size:11px;color:var(--muted);line-height:1.85;padding:20px 8px}
@media(max-width:720px){main{padding:22px 12px 40px}header{padding:10px 10px 25px}h1{font-size:33px}h2{font-size:25px}.lead{font-size:18px}section{padding:25px 21px}figure{margin:25px -10px}.two-col{grid-template-columns:1fr;gap:5px}.evidence{font-size:11px}body{font-size:16px}.figure-head{padding-left:16px}.figure-desc{padding:0 16px}}
@media print{body{background:white;font-size:10pt}main{padding:0;max-width:none}header{padding:0}h1{font-size:30pt}section{border:0;border-top:1px solid #ccc;border-radius:0;box-shadow:none;padding:22px 0;break-before:auto}.diagram{min-width:0}figure{margin:20px 0;break-inside:avoid}.diagram-scroll{overflow:visible}nav{display:none}.source{break-inside:avoid}.evidence{font-size:8pt}a{color:inherit}.lead{font-size:14pt}.legend span{-webkit-print-color-adjust:exact;print-color-adjust:exact}h2,h3{break-after:avoid}}
'''

HTML='<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>@매니저 AI 동작 설명 — 코드 기준</title><style>'+CSS+'</style></head><body><main>'+''.join(content)+'</main><script>function revealSource(){const id=location.hash.slice(1);const el=document.getElementById(id);if(el&&el.matches("details")){el.open=true;requestAnimationFrame(()=>el.scrollIntoView({block:"start"}));}}window.addEventListener("hashchange",revealSource);revealSource();</script></body></html>'
OUT.mkdir(parents=True,exist_ok=True)
(OUT/'ai-service-explained-v1.html').write_text(HTML,encoding='utf-8')
print(json.dumps({'output':str(OUT/'ai-service-explained-v1.html'),'diagrams':4,'boxes':[8,12,9,15],'source_ranges':len(sources),'source_files':len(reviewed)},ensure_ascii=False))




