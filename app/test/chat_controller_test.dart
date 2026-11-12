import 'dart:async';
import 'package:agent_desktop/host/host_supervisor.dart';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';

import 'package:agent_desktop/api/host_client.dart';
import 'package:agent_desktop/state/chat_controller.dart';
import 'package:agent_desktop/state/timeline.dart';

http.Response json(Object body, [int status = 200]) => http.Response.bytes(
    utf8.encode(jsonEncode(body)), status, headers: {'content-type': 'application/json; charset=utf-8'});

Map<String, dynamic> channel(String id, String name) => {'id': id, 'name': name, 'kind': 'manager', 'builtin': true};

/// 가짜 호스트: 계정 세 명, 프로젝트 두 개. 받은 요청의 계정 헤더와 보낸 메시지를 기록한다.
class FakeHost {
  /// 없으면 자동화 API 가 없는 호스트다
  Map<String, dynamic>? automationSummary;
  // 선택: 실행(runs/<id>) · 방향 목록 · 작업(jobs/<id>) 읽기 답. 비어 있으면 예전처럼 답하지 않는다
  final Map<String, Map<String, dynamic>> automationRuns = {};
  List<Map<String, dynamic>>? automationDirections;
  Map<String, dynamic> automationHome = {'todo': [], 'running': [], 'queue': [], 'recent': []};
  final Map<String, Map<String, dynamic>> automationJobs = {};
  /// 선택: 실행 보고서 글(`runs/<id>/report`). 11/11 끌어서 복사 시험
  final Map<String, String> automationReports = {};
  final accounts = [
    {'id': 'jisoo', 'name': '지수', 'role': 'non_dev', 'title': '기획'},
    {'id': 'hyunwoo', 'name': '현우', 'role': 'dev', 'title': '개발'},
    {'id': 'seoyeon', 'name': '서연', 'role': 'non_dev', 'title': '디자인'},
  ];
  late final List<Map<String, dynamic>> projects = [
    {
      'id': 'p1', 'name': '쇼핑앱', 'guide': '',
      'members': [
        {...accounts[0], 'tracker': 'notion', 'target': ''},
        {...accounts[1], 'tracker': 'github', 'target': 'o/r'},
      ],
      'channels': [channel('c1', '요청'), channel('c2', '개발'), channel('c3', '진행')],
      'team_chat_id': 't1',
    },
    {
      'id': 'p2', 'name': '사내 예약 시스템', 'guide': '',
      'members': [
        {...accounts[1], 'tracker': 'none', 'target': ''},
      ],
      'channels': [channel('c9', '요청')],
      'team_chat_id': 't2',
    },
  ];
  final Map<String, List<Map<String, dynamic>>> messages = {
    'c1': [
      {'role': 'user', 'content': '버튼이 안 눌려요', 'author': 'jisoo'},
    ],
  };
  final List<String?> accountHeaders = [];
  final List<String?> authHeaders = [];
  final List<String> calls = []; // «메서드 경로» 순서대로(주소 둘 시험용)
  final List<Map<String, dynamic>> bodies = []; // 메시지 · 올리기 · 요약 본문
  bool summaryOn = true;
  String officeLayout = 'a';
  bool automationDown = false;
  final List<Map<String, dynamic>> officeLayoutPuts = [];
  String officeMotion = 'on';
  final List<Map<String, dynamic>> officeMotionPuts = [];
  int pickCount = 0;
  String? rejectMessage; // 있으면 메시지 보내기에 422 와 이 안내로 답한다
  String? sseError; // 있으면 메시지 보내기에 이 오류(retryable) 이벤트로 답한다
  Completer<void>? holdMessages; // 있으면 메시지 보내기 응답을 이것이 끝날 때까지 미룬다(보내는 중 상태 시험용)
  final List<Map<String, dynamic>> personal = [];
  Map<String, dynamic> status = {
    'model': {'name': 'qwen', 'where': '127.0.0.1:8210', 'ok': true, 'message': '응답함'},
    'gpu': {'available': false, 'message': '서버 감시 도구 연결 전'},
  };
  final List<Map<String, dynamic>> saved = [];
  // 승인 결정(POST /approvals/{id}) · 파일 정리 답(POST /tools/fileflow/answer_layout)
  final List<Map<String, dynamic>> approvals = [];
  final List<Map<String, dynamic>> toolArgs = [];
  String? answerError; // 있으면 answer_layout 에 422 와 이 이유로 답한다
  String? approveError; // 있으면 승인 결정에 404 와 이 이유로 답한다
  Map<String, dynamic> answerView = {'plan_id': 'p9', 'open': 0, 'questions': [], 'before': [], 'after': []};
  // 시연 기록 정리(GET · POST /demo/reset). 받은 POST 본문을 남긴다
  Map<String, dynamic> demoPlan = {
    'github': {'repo': 'o/demo', 'issues': [{'number': 44, 'title': '쿠폰 적용 후 결제 금액 이상'}]},
    'notion': {'target': '40978aa9bb94', 'pages': [{'id': 'p1', 'title': '진행 보고 — 현우 11/02'}]},
    'problems': [],
  };
  final List<Map<String, dynamic>> demoResets = [];
  // 모델 전환(GET · PUT /model/choice). options 를 비우면 바꿀 수 없는 호스트
  bool healthy = true;
  Map<String, dynamic> cliModel = {'available': false, 'alias': null, 'options': ['haiku', 'sonnet', 'opus']};
  Map<String, dynamic> modelChoice = {
    'choice': 'server',
    'used': null,
    'options': [
      {'id': 'server', 'label': '서버 모델', 'model': 'qwen', 'where': '127.0.0.1:8210'},
      {'id': 'gpt', 'label': 'GPT', 'model': 'gpt-5.6-luna', 'where': 'api.openai.com'},
      {'id': 'auto', 'label': '자동(서버 → 안 되면 GPT)', 'model': null, 'where': null},
    ],
  };
  // 앱에서 넣은 토큰(키 → 값). 응답에는 값 대신 저장 여부만, 비밀이 아닌 칸만 값을 준다
  final Map<String, String> secrets = {};
  bool credentialsWritable = true;
  Map<String, dynamic> checkResult = {'ok': true, 'message': '연결됨 · GitHub 저장소 o/r'};
  // 토큰으로 볼 수 있는 Notion 데이터베이스(GET /trackers/notion/targets)
  Map<String, dynamic> notionTargets = {'items': [], 'message': ''};
  // 홈 일정(GET /projects/<id>/schedule). 계정별로 다른 답을 줄 수 있다. 없으면 빈 일정
  Map<String, dynamic> schedule = {'milestones': [], 'plain_pending': false};
  final Map<String, Map<String, dynamic>> schedules = {};
  // 일정 쓰기(만들기 · 고치기 · 할 일 넣기 · 순서 정하기). 받은 "메서드 경로"와 본문을 차례로 남긴다
  final List<(String, Map<String, dynamic>?)> scheduleWrites = [];
  // 있으면 일정 쓰기(제안 받기는 빼고)에 이 상태와 {"detail": 이유}로 답한다
  (int, String)? scheduleWriteFailure;
  // 순서 제안(POST .../order/suggest)과 할 일 후보(GET .../schedule/candidates)
  Map<String, dynamic> orderSuggestion = {'ok': false, 'message': '제안을 만들지 못했어요. 직접 순서를 정할 수 있어요.'};
  List<Map<String, dynamic>> scheduleCandidates = [];
  (int, String)? scheduleCandidatesFailure; // 있으면 후보 읽기에 이 상태와 {"detail": 이유}로 답한다

  Map<String, dynamic> credentialsView() {
    Map<String, dynamic> field(String key, String label, bool secret) => {
          'key': key, 'label': label, 'secret': secret, 'saved': secrets.containsKey(key),
          'source': secrets.containsKey(key) ? 'app' : 'none',
          if (!secret && secrets.containsKey(key)) 'value': secrets[key],
        };
    final atlassian = [
      field('JIRA_BASE_URL', '아틀라시안 사이트 주소', false),
      field('JIRA_EMAIL', '아틀라시안 계정 이메일', false),
      field('JIRA_API_TOKEN', '아틀라시안 API 토큰', true),
    ];
    return {
      'writable': credentialsWritable,
      'kinds': {
        'github': [field('GITHUB_TOKEN', 'GitHub 토큰', true)],
        'notion': [field('NOTION_TOKEN', 'Notion 통합 토큰', true)],
        'jira': atlassian,
        'confluence': atlassian,
        'slack': [field('SLACK_BOT_TOKEN', 'Slack 봇 토큰', true)],
      },
    };
  }

  http.Client get client => MockClient((req) async {
        final path = req.url.path;
        final who = req.headers['X-Agency-Account'];
        accountHeaders.add(who);
        authHeaders.add(req.headers['Authorization']);
        calls.add('${req.method} $path');
        if (path == '/attachments/prepare') {
          final p = (jsonDecode(req.body) as Map)['path'] as String;
          return json({'id': 'loc1.png', 'name': p.split(r'\').last, 'text': '오류 500', 'error': null});
        }
        if (path == '/uploads/loc1.png' && req.method == 'GET') return http.Response.bytes([1, 2, 3], 200);
        if (path == '/uploads' && req.method == 'POST') {
          final b = jsonDecode(req.body) as Map<String, dynamic>;
          bodies.add(b);
          return json({'id': 'srv1.png', 'name': b['name'], 'text': b['text'], 'error': null}, 201);
        }
        if (path == '/local-summary') {
          return json({'enabled': summaryOn, 'summary': summaryOn ? {'version': 1, 'turns': 2} : null});
        }
        if (path == '/local-summary/setting') {
          summaryOn = (jsonDecode(req.body) as Map)['enabled'] as bool;
          return json({'enabled': summaryOn});
        }
        if (path == '/reports/local-summary') {
          bodies.add(jsonDecode(req.body) as Map<String, dynamic>);
          return json({'ok': true}, 201);
        }
        if (path == '/automation/office-motion' && automationSummary != null) {
          if (req.method == 'PUT') {
            final b = jsonDecode(req.body) as Map<String, dynamic>;
            officeMotionPuts.add(b);
            officeMotion = b['motion'] as String;
          }
          return json({'motion': officeMotion});
        }
        if (path == '/automation/office-layout' && automationSummary != null) {
          if (req.method == 'PUT') {
            final b = jsonDecode(req.body) as Map<String, dynamic>;
            officeLayoutPuts.add(b);
            officeLayout = b['layout'] as String;
          }
          return json({'layout': officeLayout});
        }
        if (automationSummary != null && path.startsWith('/automation/') && req.method == 'GET') {
          final seg = path.substring('/automation/'.length).split('/');
          if (seg[0] == 'runs' && seg.length == 2 && automationRuns.containsKey(seg[1])) {
            return json(automationRuns[seg[1]]!);
          }
          if (seg[0] == 'runs' && seg.length == 3 && seg[2] == 'report' && automationReports.containsKey(seg[1])) {
            return json({'text': automationReports[seg[1]]!});
          }
          if (seg[0] == 'view') return json({'view': 'a'});
          if (seg[0] == 'home') return json(automationHome); // 11/11 자동화 홈
          if (seg[0] == 'directions' && automationDirections != null) {
            return json(seg.length == 1 ? automationDirections! : <String, dynamic>{});
          }
          if (seg[0] == 'jobs' && seg.length >= 2 && automationJobs.containsKey(seg[1])) {
            if (seg.length == 2) return json(automationJobs[seg[1]]!);
            if (seg[2] == 'problems') return json(<Object>[]);
            if (seg[2] == 'tools') return json({'rows': [], 'next': 0});
          }
        }
        if (path == '/automation/summary' && automationDown) return http.Response('', 500);
        if (path == '/automation/summary' && automationSummary != null) return json(automationSummary!);
        if (path == '/health') return healthy ? json({'ok': true}) : http.Response('', 500);
        if (path == '/presets') {
          return json([
            {'id': 'dev', 'name': '개발자', 'agents': []},
            {'id': 'non_dev', 'name': '비개발자', 'agents': []},
          ]);
        }
        if (path == '/agents') return json({'agents': [], 'failures': {}});
        if (path == '/accounts') return json(accounts);
        if (path == '/status') return json(status);
        if (path == '/demo/reset') {
          if (req.method == 'POST') {
            final body = jsonDecode(req.body) as Map<String, dynamic>;
            demoResets.add(body);
            return json({'deleted': body['numbers'], 'archived': body['page_ids'], 'failed': [], 'problems': []});
          }
          return json(demoPlan);
        }
        if (path == '/model/cli') {
          if (req.method == 'PUT') cliModel = {...cliModel, 'alias': (jsonDecode(req.body) as Map)['alias']};
          return json(cliModel);
        }
        if (path == '/model/choice') {
          if (req.method == 'PUT') {
            final choice = (jsonDecode(req.body) as Map)['choice'];
            modelChoice = {...modelChoice, 'choice': choice};
            final opt = (modelChoice['options'] as List).cast<Map>().firstWhere((o) => o['id'] == choice);
            status = {
              ...status,
              'model': {'name': opt['model'] ?? 'qwen', 'where': opt['where'] ?? '127.0.0.1:8210', 'ok': true,
                'message': '응답함', 'choice': choice},
            };
          }
          return json(modelChoice);
        }
        if (path == '/pick') {
          final kind = (jsonDecode(req.body) as Map)['kind'];
          pickCount++;
          return json({'paths': [kind == 'audio' ? 'C:\\rec\\회의$pickCount.m4a' : r'C:\shots\오류 화면.png']});
        }
        if (path == '/recent') {
          return json([
            {'id': 'c1', 'title': '요청', 'place': '쇼핑앱 · # 요청', 'project_id': 'p1', 'last': '버튼이 안 눌려요', 'at': '2026-10-23T00:00:00+00:00'},
          ]);
        }
        if (path == '/conversations' && req.method == 'GET') {
          final archived = req.url.queryParameters['archived'] == 'true';
          return json(personal.where((c) => c['owner'] == who && (c['archived'] == true) == archived).toList());
        }
        if (path.startsWith('/conversations/') && path.endsWith('/archive') && req.method == 'PUT') {
          final conv = personal.firstWhere((c) => c['id'] == path.split('/')[2]);
          conv['archived'] = (jsonDecode(req.body) as Map)['archived'] == true;
          return json(conv);
        }
        if (req.method == 'DELETE' && path.startsWith('/conversations/') && path.split('/').length == 3) {
          final id = path.split('/')[2];
          final conv = personal.where((c) => c['id'] == id).firstOrNull;
          if (conv == null) return json({'detail': '대화가 없다'}, 404);
          if (conv['archived'] != true) return json({'detail': '보관함에 넣은 대화만 완전히 지운다'}, 409);
          personal.remove(conv);
          messages.remove(id);
          return http.Response('', 204);
        }
        if (path == '/conversations' && req.method == 'POST') {
          final made = <String, dynamic>{'id': 'm${personal.length + 1}', 'title': '', 'owner': who, 'project_id': null};
          personal.insert(0, made);
          return json(made);
        }
        if (path == '/accounts/local' && req.method == 'POST') {
          const mine = {'id': 'local', 'name': '나', 'role': 'dev', 'title': '로컬'};
          if (!accounts.any((a) => a['id'] == 'local')) accounts.add(mine);
          return json(mine);
        }
        if (path == '/login') {
          final body = jsonDecode(req.body) as Map<String, dynamic>;
          final found = accounts.where((a) => a['id'] == body['id']).firstOrNull;
          if (found == null || body['password'] != 'demo1234') return json({'detail': '아이디나 비밀번호가 틀렸다'}, 401);
          return json({...found, 'token': 'tok-${found['id']}'});
        }
        if (req.method == 'GET' && RegExp(r'^/projects/[^/]+/schedule$').hasMatch(path)) {
          return json(schedules[who] ?? schedule);
        }
        if (req.method == 'GET' && RegExp(r'^/projects/[^/]+/schedule/candidates$').hasMatch(path)) {
          final failure = scheduleCandidatesFailure;
          if (failure != null) return json({'detail': failure.$2}, failure.$1);
          return json(scheduleCandidates);
        }
        if (req.method != 'GET' && RegExp(r'^/projects/[^/]+/schedule(/|$)').hasMatch(path)) {
          scheduleWrites.add(('${req.method} $path', req.body.isEmpty ? null : jsonDecode(req.body) as Map<String, dynamic>));
          if (path.endsWith('/order/suggest')) return json(orderSuggestion);
          final failure = scheduleWriteFailure;
          if (failure != null) return json({'detail': failure.$2}, failure.$1);
          return json({'ok': true}, req.method == 'POST' && path.endsWith('/schedule') ? 201 : 200);
        }
        if (path == '/trackers/notion/targets') return json(notionTargets);
        if (path == '/trackers') {
          return json([
            {'id': 'none', 'name': '연결 안 함', 'hint': '', 'ready': true},
            {'id': 'github', 'name': 'GitHub', 'hint': '저장소 owner/name', 'ready': true},
          ]);
        }
        if (path == '/credentials' && req.method == 'GET') return json(credentialsView());
        if (path.startsWith('/credentials/') && req.method == 'PUT') {
          if (!credentialsWritable) return json({'detail': '이 호스트에서는 앱으로 토큰을 저장할 수 없다'}, 403);
          final values = ((jsonDecode(req.body) as Map)['values'] as Map).cast<String, String>();
          values.forEach((k, v) => v.trim().isEmpty ? secrets.remove(k) : secrets[k] = v.trim());
          return json(credentialsView());
        }
        if (path.endsWith('/connection/check') && req.method == 'POST') return json(checkResult);
        if (path == '/projects' && req.method == 'GET') {
          if (who == null) return json({'detail': '계정을 먼저 고른다'}, 401);
          return json(projects.where((p) => (p['members'] as List).any((m) => (m as Map)['id'] == who)).toList());
        }
        if (path == '/projects' && req.method == 'POST') {
          final body = jsonDecode(req.body) as Map<String, dynamic>;
          if ((body['name'] as String).isEmpty) return json({'detail': '프로젝트 이름은 1~30자여야 한다'}, 422);
          saved.add(body);
          final Map<String, dynamic> made = {
            'id': 'p3', 'name': body['name'], 'guide': '',
            'members': [
              for (final a in accounts.where((a) => (body['members'] as List).contains(a['id'])))
                {...a, 'tracker': 'none', 'target': ''},
            ],
            'channels': [channel('c20', '요청')], 'team_chat_id': 't3',
          };
          projects.add(made);
          return json(made, 201);
        }
        if (path.endsWith('/connection') && req.method == 'PUT') {
          final body = jsonDecode(req.body) as Map<String, dynamic>;
          if (body['tracker'] == 'trello') return json({'detail': '모르는 작업 도구: trello'}, 422);
          final project = projects.firstWhere((p) => path.contains(p['id'] as String));
          final me = (project['members'] as List).cast<Map<String, dynamic>>().firstWhere((m) => m['id'] == who);
          me['tracker'] = body['tracker'];
          me['target'] = body['target'];
          return json(project);
        }
        if (path.endsWith('/channels') && req.method == 'POST') {
          final name = (jsonDecode(req.body) as Map)['name'] as String;
          final project = projects.firstWhere((p) => path.contains(p['id'] as String));
          final channels = project['channels'] as List;
          if (channels.any((c) => (c as Map)['name'] == name)) return json({'detail': '이미 있는 채널이다: $name'}, 409);
          final made = channel('c${channels.length + 10}', name)..['builtin'] = false;
          channels.add(made);
          return json(made, 201);
        }
        if (path.startsWith('/conversations/') && req.method == 'GET') {
          final id = path.split('/').last;
          return json({'conversation': {'id': id}, 'messages': messages[id] ?? []});
        }
        if (req.method == 'DELETE' && path.startsWith('/uploads/')) return http.Response('', 204);
        if (req.method == 'DELETE' && path.startsWith('/conversations/') && path.endsWith('/messages')) {
          final id = path.split('/')[2];
          final removed = messages.remove(id)?.length ?? 0;
          return json({'removed': removed});
        }
        if (path.endsWith('/messages') && req.method == 'POST') {
          final id = path.split('/')[2];
          final body = jsonDecode(req.body) as Map;
          bodies.add(body.cast<String, dynamic>());
          if (rejectMessage != null) return json({'detail': rejectMessage}, 422);
          if (holdMessages != null) await holdMessages!.future;
          if (sseError != null) {
            return http.Response.bytes(
                utf8.encode('event: error\ndata: {"type": "error", "message": "$sseError", "retryable": true}\n\n'
                    'event: done\ndata: {"type": "done"}\n\n'),
                200,
                headers: {'content-type': 'text/event-stream'});
          }
          final images = [
            for (final p in body['images'] as List? ?? const [])
              {'id': 'abc.png', 'name': (p as String).split(r'\').last, 'text': '로그인 버튼\n오류 500'},
          ];
          (messages[id] ??= []).add({
            'role': 'user', 'content': body['text'] as String, 'author': who,
            if (images.isNotEmpty) 'images': images,
          });
          return http.Response.bytes(utf8.encode('event: done\ndata: {"type": "done"}\n\n'), 200,
              headers: {'content-type': 'text/event-stream'});
        }
        if (path.startsWith('/approvals/') && req.method == 'POST') {
          approvals.add({'id': path.split('/').last, ...(jsonDecode(req.body) as Map).cast<String, dynamic>()});
          if (approveError != null) return json({'detail': approveError}, 404);
          return json({'ok': true});
        }
        if (path == '/tools/fileflow/answer_layout') {
          toolArgs.add(((jsonDecode(req.body) as Map)['args'] as Map).cast<String, dynamic>());
          if (answerError != null) return json({'detail': answerError}, 422);
          return json({'summary': '정리 계획', 'table': null, 'view': answerView});
        }
        return http.Response('없음', 404);
      });
}

Future<ChatController> signedIn(FakeHost host, String account) async {
  final ctrl = ChatController(HostClient(client: host.client), pollEvery: null);
  await ctrl.checkHost();
  await ctrl.chooseAccount(account);
  return ctrl;
}

void main() {
  test('연결하면 계정 목록을 불러오고, 계정을 고르기 전에는 프로젝트를 부르지 않는다', () async {
    final host = FakeHost();
    final ctrl = ChatController(HostClient(client: host.client), pollEvery: null);
    await ctrl.checkHost();
    expect(ctrl.connected, isTrue);
    expect(ctrl.accounts.map((a) => a['name']), ['지수', '현우', '서연']);
    expect(ctrl.me, isNull);
    expect(ctrl.projects, isEmpty);
  });

  test('계정을 고르면 내 프로젝트와 첫 채널이 열리고 모드는 내 직군이다', () async {
    final host = FakeHost();
    final ctrl = await signedIn(host, 'hyunwoo');
    expect(ctrl.projects.map((p) => p['name']), ['쇼핑앱', '사내 예약 시스템']);
    expect(ctrl.projectId, 'p1');
    expect(ctrl.conversationId, 'c1');
    expect(ctrl.placeName, '# 요청');
    expect(ctrl.currentPresetId, 'dev');
    expect(host.accountHeaders.last, 'hyunwoo');
    final first = ctrl.timeline.items.single as UserMessage;
    expect(first.author, 'jisoo');
  });

  test('비개발자로 들어가면 비개발자 모드이고 속한 프로젝트만 보인다', () async {
    final ctrl = await signedIn(FakeHost(), 'jisoo');
    expect(ctrl.currentPresetId, 'non_dev');
    expect(ctrl.projects.map((p) => p['name']), ['쇼핑앱']);
    expect(ctrl.members.map((m) => m['name']), ['지수', '현우']);
  });

  test('팀 채팅을 열고 보내면 내 이름으로 남는다', () async {
    final host = FakeHost();
    final ctrl = await signedIn(host, 'hyunwoo');
    await ctrl.open('t1');
    expect(ctrl.inTeamChat, isTrue);
    expect(ctrl.placeName, '팀 채팅');
    await ctrl.send('로그인 고쳤어요');
    expect(host.messages['t1']!.single['author'], 'hyunwoo');
    expect((ctrl.timeline.items.single as UserMessage).author, 'hyunwoo');
  });

  test('다른 사람이 쓴 글은 다시 불러올 때 반영된다', () async {
    final host = FakeHost();
    final ctrl = await signedIn(host, 'jisoo');
    await ctrl.open('t1');
    await ctrl.refreshOpen();
    expect(ctrl.timeline.items, isEmpty);
    host.messages['t1'] = [
      {'role': 'user', 'content': '배포 끝났어요', 'author': 'hyunwoo'},
    ];
    await ctrl.refreshOpen();
    expect((ctrl.timeline.items.single as UserMessage).text, '배포 끝났어요');
  });

  test('다른 프로젝트의 채널을 열면 그 프로젝트로 바뀐다', () async {
    final ctrl = await signedIn(FakeHost(), 'hyunwoo');
    await ctrl.open('c9');
    expect(ctrl.projectId, 'p2');
    expect(ctrl.members.map((m) => m['name']), ['현우']);
  });

  test('채널을 추가하면 지금 프로젝트에 붙고 그 채널을 연다', () async {
    final ctrl = await signedIn(FakeHost(), 'hyunwoo');
    expect(await ctrl.createChannel('디자인'), isNull);
    expect((ctrl.project!['channels'] as List).last['name'], '디자인');
    expect(ctrl.placeName, '# 디자인');
    expect(await ctrl.createChannel('디자인'), contains('이미 있는 채널'));
  });

  test('프로젝트를 만들면 그 프로젝트의 첫 채널을 연다', () async {
    final host = FakeHost();
    final ctrl = await signedIn(host, 'seoyeon');
    expect(ctrl.projects, isEmpty);
    expect(ctrl.conversationId, isNull);
    final error = await ctrl.saveProject({'name': '디자인 시스템', 'guide': '', 'members': ['seoyeon']});
    expect(error, isNull);
    expect(ctrl.projectId, 'p3');
    expect(ctrl.conversationId, 'c20');
    expect(await ctrl.saveProject({'name': '', 'guide': '', 'members': []}), contains('1~30자'));
  });

  test('계정을 바꾸면 처음 화면으로 돌아간다', () async {
    final ctrl = await signedIn(FakeHost(), 'hyunwoo');
    ctrl.signOut();
    expect(ctrl.me, isNull);
    expect(ctrl.projects, isEmpty);
    expect(ctrl.client.account, isNull);
  });

  test('내 작업 도구는 프로젝트마다 사람마다 따로다', () async {
    final host = FakeHost();
    final ctrl = await signedIn(host, 'jisoo');
    final shop = ctrl.projects.first;
    expect(ctrl.myConnection(shop)['tracker'], 'notion');
    expect(await ctrl.saveConnection('p1', 'slack', 'C123'), isNull);
    expect(ctrl.myConnection(ctrl.projects.first), containsPair('target', 'C123'));
    final hyunwoo = (ctrl.projects.first['members'] as List).firstWhere((m) => m['id'] == 'hyunwoo');
    expect(hyunwoo['tracker'], 'github'); // 다른 사람 것은 그대로
    expect(await ctrl.saveConnection('p1', 'trello', ''), contains('모르는 작업 도구'));
  });

  test('아이디 · 비밀번호로 로그인하고, 틀리면 메시지를 돌려준다', () async {
    final ctrl = ChatController(HostClient(client: FakeHost().client), pollEvery: null);
    await ctrl.checkHost();
    expect(await ctrl.login('', ''), contains('넣어 주세요'));
    expect(await ctrl.login('jisoo', '틀림'), contains('틀렸다'));
    expect(ctrl.me, isNull);
    expect(await ctrl.login('jisoo', 'demo1234'), isNull);
    expect(ctrl.meId, 'jisoo');
    expect(ctrl.client.account, 'jisoo');
  });

  test('로그인 토큰을 받아 두었다가 요청마다 붙이고, 로그아웃하면 지운다(서버 호스트용)', () async {
    final host = FakeHost();
    final ctrl = ChatController(HostClient(client: host.client), pollEvery: null);
    await ctrl.checkHost();
    expect(host.authHeaders.whereType<String>(), isEmpty);
    expect(await ctrl.login('jisoo', 'demo1234'), isNull);
    expect(ctrl.client.token, 'tok-jisoo');
    host.authHeaders.clear();
    await ctrl.client.projects();
    expect(host.authHeaders.last, 'Bearer tok-jisoo');
    ctrl.signOut();
    expect(ctrl.client.token, isNull);
    await ctrl.client.accounts();
    expect(host.authHeaders.last, isNull);
  });

  test('새 글은 1초마다 물어본다(다른 PC 의 글이 늦게 보이지 않게, 실시간 구독은 이슈로)', () {
    expect(ChatController(HostClient(client: FakeHost().client)).pollEvery, const Duration(seconds: 1));
  });

  test('호스트 주소는 실행할 때 정한다(기본은 내 PC 127.0.0.1:8765)', () {
    expect(HostClient.defaultUrl, 'http://127.0.0.1:8765');
    expect(HostClient().baseUrl, HostClient.defaultUrl);
  });

  test('로그인하면 홈이 열리고 최근 대화 · 모델 상태를 불러온다', () async {
    final ctrl = await signedIn(FakeHost(), 'hyunwoo');
    expect(ctrl.view, Screen.home);
    expect(ctrl.recent.single['place'], '쇼핑앱 · # 요청');
    await ctrl.refreshStatus();
    expect((ctrl.status!['model'] as Map)['ok'], isTrue);
    expect((ctrl.status!['gpu'] as Map)['available'], isFalse);
  });

  test('모델 상태를 읽을 때 고를 수 있는 모델도 함께 읽는다', () async {
    final ctrl = await signedIn(FakeHost(), 'hyunwoo');
    await ctrl.refreshStatus();
    expect(ctrl.modelChoice!['choice'], 'server');
    expect((ctrl.modelChoice!['options'] as List).map((o) => o['id']), ['server', 'gpt', 'auto']);
  });

  test('드롭다운에서 모델을 바꾸면 호스트에 저장하고 상태를 다시 읽는다', () async {
    final host = FakeHost();
    final ctrl = await signedIn(host, 'hyunwoo');
    await ctrl.setModelChoice('gpt');
    expect(host.modelChoice['choice'], 'gpt');
    expect(ctrl.modelChoice!['choice'], 'gpt');
    expect((ctrl.status!['model'] as Map)['name'], 'gpt-5.6-luna');   // 예전 값이 남지 않는다
  });

  test('CLI 모델을 읽고 바꾼다', () async {
    final host = FakeHost()..cliModel = {'available': true, 'alias': 'haiku', 'options': ['haiku', 'sonnet', 'opus']};
    final ctrl = await signedIn(host, 'hyunwoo');
    await ctrl.refreshStatus();
    expect(ctrl.canPickCliModel, isTrue);
    await ctrl.setCliModel('sonnet');
    expect(host.cliModel['alias'], 'sonnet');
    expect(ctrl.cliModel!['alias'], 'sonnet');
  });

  test('CLI가 없는 호스트면 CLI 모델을 고를 수 없다', () async {
    final ctrl = await signedIn(FakeHost(), 'hyunwoo');
    await ctrl.refreshStatus();
    expect(ctrl.canPickCliModel, isFalse);
  });

  test('checkHost는 연결 확인 전에 호스트를 켠다', () async {
    final host = FakeHost();
    var started = false;
    final sup = HostSupervisor(
      'http://127.0.0.1:8765',
      probe: () async {
        started = true;
        return HostProbe.ours;
      },
      findHost: () => null,
      pythonExists: (_) => true,
      start: (_, __) async {},
      readLog: () async => '',
      delay: () async {},
    );
    final ctrl = ChatController(HostClient(client: host.client), pollEvery: null, supervisor: sup);
    await ctrl.checkHost();
    expect(started, isTrue);
    expect(ctrl.connected, isTrue);
    expect(ctrl.hostMessage, isNull);
  });

  test('호스트를 못 켜면 이유와 기록을 내준다', () async {
    final host = FakeHost();
    final sup = HostSupervisor(
      'http://127.0.0.1:8765',
      probe: () async => HostProbe.down,
      findHost: () => 'C:/h',
      pythonExists: (_) => true,
      start: (_, __) async {},
      readLog: () async => 'Traceback',
      delay: () async {},
      attempts: 1,
    );
    final ctrl = ChatController(HostClient(client: host.client), pollEvery: null, supervisor: sup);
    await ctrl.checkHost();
    expect(ctrl.hostMessage, contains('켜지지'));
    expect(ctrl.hostLogTail, 'Traceback');
  });

  test('모델을 바꿀 수 없는 호스트면 고를 것이 없다', () async {
    final host = FakeHost()..modelChoice = {'choice': null, 'options': [], 'used': null};
    final ctrl = await signedIn(host, 'hyunwoo');
    await ctrl.refreshStatus();
    expect(ctrl.canSwitchModel, isFalse);
  });

  test('홈의 파일 정리 카드는 프로젝트 밖 내 대화를 연다', () async {
    final host = FakeHost();
    final ctrl = await signedIn(host, 'hyunwoo');
    await ctrl.newPersonal(hint: '예: 다운로드 정리');
    expect(ctrl.view, Screen.chat);
    expect(ctrl.inPersonal, isTrue);
    expect(ctrl.placeName, '새 대화');
    expect(ctrl.composerHint, '예: 다운로드 정리');
    expect(host.personal.single['owner'], 'hyunwoo');
    expect(ctrl.projectId, 'p1'); // 프로젝트 선택은 그대로 둔다
  });

  test('홈 카드의 진행 보고 · 할 일은 프로젝트 채널로 간다', () async {
    final ctrl = await signedIn(FakeHost(), 'hyunwoo');
    expect(await ctrl.openChannelNamed('개발'), isTrue);
    expect(ctrl.placeName, '# 개발');
    expect(ctrl.view, Screen.chat);
    expect(await ctrl.openChannelNamed('없는 채널'), isFalse);
  });

  test('이미지를 붙여 보내면 호스트가 읽은 글자와 함께 다시 그린다', () async {
    final host = FakeHost();
    final ctrl = await signedIn(host, 'jisoo');
    await ctrl.open('c1');
    expect(await ctrl.attachImages(), isNull);
    expect(ctrl.pendingImages, [r'C:\shots\오류 화면.png']);
    await ctrl.send('');
    expect(ctrl.pendingImages, isEmpty);
    final sent = host.messages['c1']!.last;
    expect(sent['content'], '(이미지 첨부)');
    final shown = ctrl.timeline.items.whereType<UserMessage>().last;
    expect(shown.images.single['id'], 'abc.png'); // 다시 불러와 미리보기 주소 · 글자를 받는다
    expect(shown.images.single['text'], contains('오류 500'));
  });

  group('파일 정리 승인 카드', () {
    ApprovalCard layoutCard() => ApprovalCard('ap1', 'call1', '정리 계획', null)
      ..layout = {'plan_id': 'p9', 'open': 1, 'questions': [], 'before': [], 'after': []};

    test('answer success replaces view', () async {
      final host = FakeHost();
      final ctrl = await signedIn(host, 'jisoo');
      final card = layoutCard();
      var notified = 0;
      ctrl.addListener(() => notified++);
      await ctrl.answerLayout(card, 1, 0);
      expect(host.toolArgs.single, {'plan_id': 'p9', 'question': 1, 'option': 0});
      expect(card.layout!['open'], 0);
      expect(card.layoutError, isNull);
      expect(card.answering, isFalse);
      expect(notified, greaterThanOrEqualTo(2)); // 답하는 중 · 끝
    });

    test('answer failure keeps previous view', () async {
      final host = FakeHost()..answerError = '시스템 폴더로는 옮기지 않는다';
      final ctrl = await signedIn(host, 'jisoo');
      final card = layoutCard();
      final before = card.layout;
      await ctrl.answerLayout(card, 1, 0);
      expect(card.layout, same(before));
      expect(card.layoutError, '답을 반영하지 못했어요: 시스템 폴더로는 옮기지 않는다');
      expect(card.answering, isFalse);
    });

    test('고칠 부분을 적으면 그 말을 거절에 실어 보내고 따로 메시지를 보내지 않는다', () async {
      final host = FakeHost();
      final ctrl = await signedIn(host, 'jisoo');
      await ctrl.open('c1');
      final card = layoutCard();
      ctrl.timeline.items.add(card);
      final sentBefore = host.bodies.length;
      await ctrl.reviseLayout(card, '회의록은 문서/회의로');
      expect(host.approvals.single, {'id': 'ap1', 'approve': false, 'note': '회의록은 문서/회의로'});
      expect(card.decided, isFalse);
      expect(host.bodies.length, sentBefore); // 채팅 메시지는 보내지 않는다
      final shown = ctrl.timeline.items.last;
      expect(shown, isA<UserMessage>());
      expect((shown as UserMessage).text, '고칠 부분: 회의록은 문서/회의로');
    });

    test('보내는 중이어도 기다리지 않고 바로 거절에 실어 보낸다', () async {
      final host = FakeHost()..holdMessages = Completer<void>();
      final ctrl = await signedIn(host, 'jisoo');
      await ctrl.open('c1');
      final turn = ctrl.send('파일 정리해 줘'); // 승인 카드를 기다리는 차례
      await pumpEventQueue();
      expect(ctrl.busy, isTrue);
      final card = layoutCard();
      ctrl.timeline.items.add(card);
      await ctrl.reviseLayout(card, '회의록은 문서/회의로');
      expect(host.approvals.single, {'id': 'ap1', 'approve': false, 'note': '회의록은 문서/회의로'});
      expect(host.bodies.map((b) => b['text']), ['파일 정리해 줘']);
      host.holdMessages!.complete();
      await turn;
      expect(host.bodies.map((b) => b['text']), ['파일 정리해 줘']);
    });

    test('거절을 전달하지 못하면 고칠 부분을 입력칸에 되돌리고 오류를 보인다', () async {
      final host = FakeHost()..approveError = '대기 중인 승인이 없다';
      final ctrl = await signedIn(host, 'jisoo');
      await ctrl.open('c1');
      final card = layoutCard();
      ctrl.timeline.items.add(card);
      final version = ctrl.draftVersion;
      final sentBefore = host.bodies.length;
      await ctrl.reviseLayout(card, '회의록은 문서/회의로');
      expect(host.bodies.length, sentBefore);
      expect(ctrl.draft, '회의록은 문서/회의로');
      expect(ctrl.draftVersion, version + 1);
      expect(ctrl.timeline.items.whereType<UserMessage>().map((m) => m.text), isNot(contains('고칠 부분: 회의록은 문서/회의로')));
      expect(ctrl.timeline.items.whereType<ErrorItem>().map((e) => e.message),
          contains(startsWith('결정을 전달하지 못했다')));
    });

    test('승인 · 거절 버튼은 고칠 말 없이 보낸다', () async {
      final host = FakeHost();
      final ctrl = await signedIn(host, 'jisoo');
      await ctrl.open('c1');
      await ctrl.approve('ap1', true);
      expect(host.approvals.single, {'id': 'ap1', 'approve': true});
    });
  });
}
